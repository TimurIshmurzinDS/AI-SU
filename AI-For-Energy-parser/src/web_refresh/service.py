from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from src.web_pipeline.global_service import (
    WebGlobalEntityIntegrationService,
)
from src.web_projection.service import (
    DEFAULT_SOURCES,
)
from src.web_refresh.change_detector import (
    WebChangeDetector,
)
from src.web_refresh.freshness import (
    source_is_stale,
)
from src.web_refresh.snapshot import (
    WebSnapshotManager,
)
from src.web_refresh.state import (
    WebRefreshStateStore,
)


class WebRefreshService:
    def __init__(
        self,
    ):
        self.snapshots = (
            WebSnapshotManager()
        )

        self.state_store = (
            WebRefreshStateStore()
        )

        self.global_service = (
            WebGlobalEntityIntegrationService()
        )

        self.detector = (
            WebChangeDetector()
        )

    def collect_current_facts(
        self,
        *,
        offline: bool = False,
    ):
        facts = []

        for source in DEFAULT_SOURCES:
            output, _path = (
                self.global_service
                .resolve(
                    source,
                    apply=False,
                    offline=offline,
                )
            )

            facts.extend(
                output[
                    "canonical_facts"
                ]
            )

        return facts

    def run(
        self,
        *,
        apply: bool,
        fetch_snapshots: bool = True,
    ):
        prior_state = (
            self.state_store.load()
        )

        snapshot_records = []
        snapshot_by_source = {}

        if fetch_snapshots:
            for source in DEFAULT_SOURCES:
                record = (
                    self.snapshots.fetch(
                        source
                    )
                )

                snapshot_records.append(
                    record.__dict__
                )

                snapshot_by_source[
                    source
                ] = record.sha256

        facts = (
            self.collect_current_facts(offline=not fetch_snapshots)
        )

        events, new_state = (
            self.detector.compare(
                current_facts=facts,
                prior_state=prior_state,
                snapshot_by_source=snapshot_by_source,
            )
        )

        now = (
            datetime.now(
                timezone.utc
            )
            .isoformat()
        )

        for source in DEFAULT_SOURCES:
            source_state = dict(
                new_state.get(
                    "sources",
                    {}
                ).get(
                    source,
                    {}
                )
            )

            source_state[
                "last_refresh_at"
            ] = now

            if (
                source
                in snapshot_by_source
            ):
                source_state[
                    "snapshot_sha256"
                ] = (
                    snapshot_by_source[
                        source
                    ]
                )

            source_state[
                "status"
            ] = "CURRENT"

            new_state.setdefault(
                "sources",
                {}
            )[
                source
            ] = source_state

        for identity_key, fact_state in (
            new_state.get(
                "facts",
                {}
            ).items()
        ):
            if (
                fact_state.get(
                    "status"
                )
                in {
                    "SUPERSEDED",
                    "MISSING",
                }
            ):
                continue

            last_seen_at = (
                fact_state.get(
                    "last_seen_at"
                )
            )

            if (
                last_seen_at
                and source_is_stale(
                    fact_state[
                        "source_name"
                    ],
                    last_seen_at,
                )
            ):
                fact_state[
                    "status"
                ] = "STALE"

        counts = {}

        for event in events:
            event_name = (
                event[
                    "event"
                ]
            )

            counts[
                event_name
            ] = (
                counts.get(
                    event_name,
                    0,
                )
                + 1
            )

        if apply:
            self.state_store.save(
                new_state
            )

        result = {
            "mode":
            (
                "APPLY"
                if apply
                else "DRY_RUN"
            ),

            "snapshots":
            snapshot_records,

            "facts_seen":
            len(
                facts
            ),

            "events":
            events,

            "event_counts":
            counts,

            "state_facts":
            len(
                new_state.get(
                    "facts",
                    {}
                )
            ),

            "state_written":
            apply,

            "sources":
            new_state.get(
                "sources",
                {}
            ),
        }

        target = Path(
            "storage/web_refresh/"
            + (
                "apply.json"
                if apply
                else "dry_run.json"
            )
        )

        target.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        target.write_text(
            json.dumps(
                result,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        return (
            result,
            target,
        )

    def inspect_state(
        self,
    ):
        return (
            self.state_store.load()
        )
