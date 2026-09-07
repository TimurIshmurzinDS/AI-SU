from __future__ import annotations

import json
import uuid
from pathlib import Path

from src.canonical.models import CanonicalEntity, EntitySourceRef
from src.canonical.name_cleanup import EntityNameCleaner
from src.canonical.normalization import (
    canonical_display_name,
    normalized_entity_name,
    normalized_region,
)

ENTITY_NAMESPACE = uuid.UUID("d69b971f-9f58-47ea-bbbc-6b64c2f5b3ef")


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

        for entity in self.entities.values():
            region_key = normalized_region(entity.region)

            for name in [entity.canonical_name, *entity.aliases]:
                key = (
                    entity.entity_type,
                    normalized_entity_name(name),
                    region_key,
                )
                self.lookup[key] = entity.entity_id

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
        key = (
            entity_type,
            normalized_entity_name(raw_name),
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
        rebuild_lookup: bool = True,
    ) -> tuple[CanonicalEntity, bool]:
        identity_name = identity_name or raw_name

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

        if existing is not None:
            clean_display = canonical_display_name(identity_name)

            if clean_display and clean_display != existing.canonical_name:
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
                self._rebuild_lookup()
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

        self._add_source_ref(
            entity,
            asset_id=asset_id,
            source_name=source_name,
            raw_name=raw_name,
            evidence_ids=evidence_ids,
        )

        self.entities[entity.entity_id] = entity
        if rebuild_lookup:
            self._rebuild_lookup()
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
