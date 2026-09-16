from __future__ import annotations

import json
from pathlib import Path

import psycopg

from src.web_projection.dwh import WebDWHProjector
from src.web_refresh.identity import fact_identity_key
from src.web_refresh.semantic_fingerprint import semantic_fingerprint_by_source
from src.web_refresh.service import WebRefreshService


PROJECTABLE_EVENTS = {"NEW", "CHANGED"}


class WebIncrementalProjectionService:
    def __init__(self):
        self.refresh = WebRefreshService()
        self.dwh = WebDWHProjector()

    def _collect_fact_map(self, *, offline: bool = False):
        facts = self.refresh.collect_current_facts(offline=offline)
        return facts, {
            fact_identity_key(fact): fact
            for fact in facts
        }

    def _mark_superseded(
        self,
        *,
        changed_events: list[dict],
        apply: bool,
    ) -> dict:
        summary = {
            "eligible": 0,
            "updated": 0,
            "missing": 0,
        }
        if not changed_events:
            return summary

        with psycopg.connect(self.dwh.database_url) as conn:
            with conn.cursor() as cur:
                for event in changed_events:
                    old_fact_id = event.get("old_canonical_fact_id")
                    new_fact_id = event.get("new_canonical_fact_id")
                    if not old_fact_id:
                        continue

                    summary["eligible"] += 1
                    cur.execute(
                        '''
                        SELECT canonical_metadata
                        FROM fact_observation
                        WHERE canonical_fact_id = %s
                        LIMIT 1
                        ''',
                        (old_fact_id,),
                    )
                    row = cur.fetchone()
                    if not row:
                        summary["missing"] += 1
                        continue

                    metadata = dict(row[0] or {})
                    if (
                        metadata.get("version_status") == "SUPERSEDED"
                        and metadata.get("superseded_by") == new_fact_id
                    ):
                        continue

                    if apply:
                        metadata["version_status"] = "SUPERSEDED"
                        metadata["superseded_by"] = new_fact_id
                        metadata["refresh_event"] = "CHANGED"
                        cur.execute(
                            '''
                            UPDATE fact_observation
                            SET canonical_metadata = %s::jsonb,
                                updated_at = now()
                            WHERE canonical_fact_id = %s
                            ''',
                            (
                                json.dumps(
                                    metadata,
                                    ensure_ascii=False,
                                    default=str,
                                ),
                                old_fact_id,
                            ),
                        )
                    summary["updated"] += 1

            if apply:
                conn.commit()
            else:
                conn.rollback()

        return summary

    def _mark_current(
        self,
        *,
        facts: list[dict],
        apply: bool,
    ) -> int:
        if not facts:
            return 0

        updated = 0
        with psycopg.connect(self.dwh.database_url) as conn:
            with conn.cursor() as cur:
                for fact in facts:
                    cur.execute(
                        '''
                        SELECT canonical_metadata
                        FROM fact_observation
                        WHERE canonical_fact_id = %s
                        LIMIT 1
                        ''',
                        (fact["canonical_fact_id"],),
                    )
                    row = cur.fetchone()
                    if not row:
                        continue

                    metadata = dict(row[0] or {})
                    if metadata.get("version_status") == "CURRENT":
                        continue

                    if apply:
                        metadata["version_status"] = "CURRENT"
                        metadata["refresh_event"] = "NEW_OR_CHANGED"
                        cur.execute(
                            '''
                            UPDATE fact_observation
                            SET canonical_metadata = %s::jsonb,
                                updated_at = now()
                            WHERE canonical_fact_id = %s
                            ''',
                            (
                                json.dumps(
                                    metadata,
                                    ensure_ascii=False,
                                    default=str,
                                ),
                                fact["canonical_fact_id"],
                            ),
                        )
                    updated += 1

            if apply:
                conn.commit()
            else:
                conn.rollback()

        return updated

    def run(
        self,
        *,
        apply: bool,
        fetch_snapshots: bool = True,
    ):
        before_counts = self.dwh.counts()

        refresh_result, refresh_path = self.refresh.run(
            apply=apply,
            fetch_snapshots=fetch_snapshots,
        )

        facts, fact_map = self._collect_fact_map(offline=not fetch_snapshots)
        semantic_hashes = semantic_fingerprint_by_source(facts)

        projectable_events = [
            event
            for event in refresh_result["events"]
            if event.get("event") in PROJECTABLE_EVENTS
        ]

        selected = []
        seen = set()
        for event in projectable_events:
            key = event.get("identity_key")
            fact = fact_map.get(key)
            if not fact or key in seen:
                continue
            seen.add(key)
            selected.append(fact)

        numeric, _ = self.dwh.classify(selected)
        dwh_summary, dwh_skipped = self.dwh.project(
            facts=selected,
            apply=apply,
        )

        changed_events = [
            event
            for event in projectable_events
            if event.get("event") == "CHANGED"
        ]

        superseded = self._mark_superseded(
            changed_events=changed_events,
            apply=apply,
        )
        current_marked = self._mark_current(
            facts=numeric,
            apply=apply,
        )

        after_counts = self.dwh.counts()

        persisted_state = self.refresh.state_store.load()
        source_semantics = {}

        for source_name, fingerprint in semantic_hashes.items():
            previous = (
                persisted_state
                .get("sources", {})
                .get(source_name, {})
                .get("semantic_sha256")
            )
            source_semantics[source_name] = {
                "semantic_sha256": fingerprint,
                "previous_semantic_sha256": previous,
                "semantic_changed": (
                    previous != fingerprint
                    if previous
                    else True
                ),
            }

        if apply:
            state = self.refresh.state_store.load()
            for source_name, info in source_semantics.items():
                state.setdefault("sources", {}).setdefault(
                    source_name,
                    {},
                )
                state["sources"][source_name]["semantic_sha256"] = (
                    info["semantic_sha256"]
                )
            self.refresh.state_store.save(state)

        result = {
            "mode": "APPLY" if apply else "DRY_RUN",
            "refresh": {
                "path": str(refresh_path),
                "event_counts": refresh_result["event_counts"],
                "facts_seen": refresh_result["facts_seen"],
                "snapshots": refresh_result["snapshots"],
            },
            "semantic_fingerprints": source_semantics,
            "projection": {
                "projectable_events": len(projectable_events),
                "selected_facts": len(selected),
                "numeric_facts": len(numeric),
                "metadata_skipped": len(dwh_skipped),
                "dwh": dwh_summary.__dict__,
                "superseded": superseded,
                "current_marked": current_marked,
                "graph_reloaded": False,
                "graph_reason": (
                    "Fact-only incremental refresh; "
                    "no new entity/relation projection required."
                ),
            },
            "dwh_before": before_counts,
            "dwh_after": after_counts,
        }

        target = Path(
            "storage/web_refresh/"
            + (
                "incremental_apply.json"
                if apply
                else "incremental_dry_run.json"
            )
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return result, target
