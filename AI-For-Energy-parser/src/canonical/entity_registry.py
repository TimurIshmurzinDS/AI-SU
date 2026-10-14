from __future__ import annotations

import json
import uuid
from pathlib import Path

from src.canonical.models import CanonicalEntity, EntitySourceRef
from src.canonical.name_cleanup import EntityNameCleaner
from src.canonical.normalization import (
    canonical_display_name,
    normalized_entity_name,
    normalized_hydrological_station_name,
    normalized_region,
)

ENTITY_NAMESPACE = uuid.UUID("d69b971f-9f58-47ea-bbbc-6b64c2f5b3ef")


def _identity_name_key(entity_type: str, value: str) -> str:
    """Normalize multilingual type words without fuzzy entity matching."""
    name = normalized_entity_name(value)
    tokens_by_type = {
        "lake": (
            "lake", "ozero", "озеро", "оз", "көл", "көлі", "koli", "köli",
        ),
        "reservoir": (
            "reservoir", "водохранилище", "вдхр", "бөгені", "bogeni", "bögeni",
        ),
        "river": (
            "river", "reka", "река", "р", "өзені", "озени",
        ),
    }
    tokens = tokens_by_type.get(entity_type)
    if not tokens:
        return name
    words = name.replace(".", " ").split()
    while words and words[0] in tokens:
        words.pop(0)
    while words and words[-1] in tokens:
        words.pop()
    return " ".join(words) or name


def _dump(model):
    if hasattr(model, "model_dump"):
        return model.model_dump(mode="json")
    return model.dict()


class EntityRegistry:
    def __init__(
        self,
        path: str | Path = "storage/canonical/entities.jsonl",
    ):
        self.path = Path(path)
        self.entities: dict[str, CanonicalEntity] = {}
        self.lookup: dict[tuple[str, str, str], str] = {}
        self.global_name_lookup: dict[tuple[str, str], set[str]] = {}
        self.source_asset_lookup: dict[str, set[str]] = {}
        self.hydrological_station_lookup: dict[str, set[str]] = {}
        self.cleaner = EntityNameCleaner()
        self._load()

    def _load(self):
        if not self.path.exists():
            return

        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue

                payload = json.loads(line)

                if hasattr(CanonicalEntity, "model_validate"):
                    entity = CanonicalEntity.model_validate(payload)
                else:
                    entity = CanonicalEntity(**payload)

                self.entities[entity.entity_id] = entity

        self._rebuild_lookup()

    def _rebuild_lookup(self):
        self.lookup = {}
        self.global_name_lookup = {}
        self.source_asset_lookup = {}
        self.hydrological_station_lookup = {}

        for entity in self.entities.values():
            self._index_entity(entity)

    def _index_entity(self, entity: CanonicalEntity) -> None:
        """Refresh lookup entries touched by one entity.

        Canonical builds can attach dozens of facts to the same entity.  A
        full registry rebuild per fact made source closure quadratic while no
        identity decision changed.  Historical names remain valid aliases, so
        adding the current keys is sufficient between full load/cleanup
        rebuilds.
        """
        # Reviewed duplicate identities remain in the immutable registry for
        # provenance, but must never win a future identity lookup.
        if (entity.metadata or {}).get("canonical_redirect_to"):
            return

        region_key = normalized_region(entity.region)
        for ref in entity.source_refs:
            self.source_asset_lookup.setdefault(ref.asset_id, set()).add(
                entity.entity_id
            )
        for name in [entity.canonical_name, *entity.aliases]:
            name_key = _identity_name_key(entity.entity_type, name)
            self.lookup[(entity.entity_type, name_key, region_key)] = entity.entity_id
            self.global_name_lookup.setdefault(
                (entity.entity_type, name_key), set()
            ).add(entity.entity_id)
            if (
                entity.entity_type == "hydrological_station"
                and entity.metadata.get("post_code") is not None
            ):
                station_key = normalized_hydrological_station_name(name)
                if station_key:
                    self.hydrological_station_lookup.setdefault(
                        station_key, set()
                    ).add(entity.entity_id)

    def _stable_id(
        self,
        *,
        entity_type: str,
        normalized_name: str,
        region: str | None,
    ) -> str:
        identity = "|".join([
            entity_type,
            normalized_name,
            normalized_region(region),
        ])
        return "ent_" + uuid.uuid5(ENTITY_NAMESPACE, identity).hex

    def resolve_exact(
        self,
        *,
        raw_name: str,
        entity_type: str,
        region: str | None,
    ) -> CanonicalEntity | None:
        # The hydropost registry is the authoritative identity layer. Prefer a
        # unique registry signature even when an older bulletin-only entity
        # with the same raw label already exists for a region.
        if entity_type == "hydrological_station":
            station_key = normalized_hydrological_station_name(raw_name)
            matches = self.hydrological_station_lookup.get(station_key, set())
            if len(matches) == 1:
                return self.entities[next(iter(matches))]

        key = (
            entity_type,
            _identity_name_key(entity_type, raw_name),
            normalized_region(region),
        )
        entity_id = self.lookup.get(key)

        if entity_id is None:
            return None

        return self.entities[entity_id]

    def get_or_create(
        self,
        *,
        raw_name: str,
        entity_type: str,
        region: str | None,
        asset_id: str,
        source_name: str | None,
        evidence_ids: list[str],
        identity_name: str | None = None,
        metadata_updates: dict | None = None,
        aliases: list[str] | None = None,
        rebuild_lookup: bool = True,
    ) -> tuple[CanonicalEntity, bool]:
        identity_name = identity_name or raw_name

        # Raw content assets may contain many entities and are not identity
        # keys. Namespaced per-record references (GeoNames IDs, curated keys,
        # semantic summaries) are stable external identities.
        source_matches = (
            self.source_asset_lookup.get(asset_id, set())
            if not str(asset_id).startswith("asset_")
            else set()
        )
        existing = self.entities[next(iter(source_matches))] if len(source_matches) == 1 else None

        # A reviewed source-specific identity mapping is stronger than the
        # source row's generic/unknown region.  Prefer a single explicitly
        # in-scope canonical target even if an older unscoped duplicate with
        # the same display name exists for that region.
        if existing is None and identity_name != raw_name:
            identity_matches = self.global_name_lookup.get(
                (entity_type, _identity_name_key(entity_type, identity_name)),
                set(),
            )
            scoped_matches = [
                entity_id
                for entity_id in identity_matches
                if str(
                    (self.entities[entity_id].metadata or {}).get("scope_status") or ""
                ).upper() == "IN_SCOPE"
                and not (self.entities[entity_id].metadata or {}).get("reference_layer_only")
            ]
            if len(scoped_matches) == 1:
                existing = self.entities[scoped_matches[0]]

        if existing is None:
            existing = self.resolve_exact(
                raw_name=identity_name,
                entity_type=entity_type,
                region=region,
            )

        if existing is None and identity_name != raw_name:
            existing = self.resolve_exact(
                raw_name=raw_name,
                entity_type=entity_type,
                region=region,
            )

        matched_by_alias = False
        if existing is None:
            for alias in aliases or []:
                existing = self.resolve_exact(
                    raw_name=alias,
                    entity_type=entity_type,
                    region=region,
                )
                if existing is None:
                    matches = self.global_name_lookup.get(
                        (entity_type, _identity_name_key(entity_type, alias)), set()
                    )
                    # Country-wide river/station names are frequently
                    # homonyms (for example, several different Aksu rivers).
                    # They need spatial or registry evidence, not a global
                    # alias-only merge.
                    if (
                        entity_type not in {"river", "hydrological_station"}
                        and len(matches) == 1
                    ):
                        existing = self.entities[next(iter(matches))]
                if existing is not None:
                    matched_by_alias = True
                    break

        if existing is not None:
            clean_display = canonical_display_name(identity_name)

            authoritative_hydropost = (
                existing.entity_type == "hydrological_station"
                and existing.metadata.get("post_code") is not None
                and str(source_name or "").casefold().strip() == "kazhydromet"
            )

            if (
                not authoritative_hydropost
                and not matched_by_alias
                and clean_display
                and clean_display != existing.canonical_name
            ):
                old_name = existing.canonical_name

                if old_name not in existing.aliases:
                    existing.aliases.append(old_name)

                existing.canonical_name = clean_display
                existing.normalized_name = normalized_entity_name(
                    clean_display
                )

            if (
                raw_name != existing.canonical_name
                and raw_name not in existing.aliases
            ):
                existing.aliases.append(raw_name)

            for alias in aliases or []:
                clean_alias = canonical_display_name(alias)
                if (
                    clean_alias
                    and clean_alias != existing.canonical_name
                    and clean_alias not in existing.aliases
                ):
                    existing.aliases.append(clean_alias)

            if metadata_updates:
                existing.metadata.update(metadata_updates)

            self._add_source_ref(
                existing,
                asset_id=asset_id,
                source_name=source_name,
                raw_name=raw_name,
                evidence_ids=evidence_ids,
            )

            if rebuild_lookup:
                self._index_entity(existing)
            return existing, False

        display = canonical_display_name(identity_name)
        normalized = normalized_entity_name(display)

        entity = CanonicalEntity(
            entity_id=self._stable_id(
                entity_type=entity_type,
                normalized_name=normalized,
                region=region,
            ),
            entity_type=entity_type,
            canonical_name=display,
            normalized_name=normalized,
            region=region,
            metadata=dict(metadata_updates or {}),
        )

        if raw_name != display and raw_name not in entity.aliases:
            entity.aliases.append(raw_name)

        for alias in aliases or []:
            clean_alias = canonical_display_name(alias)
            if clean_alias and clean_alias != display and clean_alias not in entity.aliases:
                entity.aliases.append(clean_alias)

        self._add_source_ref(
            entity,
            asset_id=asset_id,
            source_name=source_name,
            raw_name=raw_name,
            evidence_ids=evidence_ids,
        )

        self.entities[entity.entity_id] = entity
        if rebuild_lookup:
            self._index_entity(entity)
        return entity, True

    def cleanup_existing(
        self,
        *,
        source_name: str | None = None,
    ) -> dict:
        changed = 0
        aliases_added = 0
        annotations_added = 0
        skipped = 0

        source_filter = str(source_name or "").strip().casefold()

        for entity in self.entities.values():
            matching_refs = [
                ref
                for ref in entity.source_refs
                if (
                    not source_filter
                    or str(ref.source_name or "").strip().casefold()
                    == source_filter
                )
            ]

            if not matching_refs:
                skipped += 1
                continue

            effective_source = matching_refs[0].source_name

            cleaned = self.cleaner.clean(
                source_name=effective_source,
                raw_name=entity.canonical_name,
            )

            if (
                cleaned.canonical_name
                and cleaned.canonical_name != entity.canonical_name
            ):
                old_name = entity.canonical_name

                if old_name not in entity.aliases:
                    entity.aliases.append(old_name)
                    aliases_added += 1

                entity.canonical_name = canonical_display_name(
                    cleaned.canonical_name
                )
                entity.normalized_name = normalized_entity_name(
                    entity.canonical_name
                )
                changed += 1

            if cleaned.annotations:
                marker_map = entity.metadata.setdefault(
                    "source_name_annotations",
                    {}
                )
                before = dict(marker_map)
                marker_map.update(cleaned.annotations)

                if marker_map != before:
                    annotations_added += 1

        self._rebuild_lookup()

        return {
            "changed_entities": changed,
            "aliases_added": aliases_added,
            "annotations_added": annotations_added,
            "skipped_entities": skipped,
            "total_entities": len(self.entities),
        }

    def add_alias(
        self,
        *,
        entity_id: str,
        alias: str,
    ):
        entity = self.entities[entity_id]

        if (
            alias != entity.canonical_name
            and alias not in entity.aliases
        ):
            entity.aliases.append(alias)

        self._rebuild_lookup()

    def _add_source_ref(
        self,
        entity: CanonicalEntity,
        *,
        asset_id: str,
        source_name: str | None,
        raw_name: str,
        evidence_ids: list[str],
    ):
        for ref in entity.source_refs:
            if ref.asset_id == asset_id and ref.raw_name == raw_name:
                ref.evidence_ids = sorted(
                    set(ref.evidence_ids + evidence_ids)
                )
                return

        entity.source_refs.append(
            EntitySourceRef(
                asset_id=asset_id,
                source_name=source_name,
                raw_name=raw_name,
                evidence_ids=sorted(set(evidence_ids)),
            )
        )

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)

        with self.path.open("w", encoding="utf-8") as handle:
            for entity in sorted(
                self.entities.values(),
                key=lambda item: (
                    item.entity_type,
                    item.region or "",
                    item.canonical_name,
                ),
            ):
                handle.write(
                    json.dumps(
                        _dump(entity),
                        ensure_ascii=False,
                    )
                    + "\n"
                )

    def all(self):
        return list(self.entities.values())
