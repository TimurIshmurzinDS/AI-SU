from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.web_semantics.models import WebSemanticEntity, WebSemanticPreview
from src.web_pipeline.models import WebCanonicalFact


GLOBAL_ENTITY_NAMESPACE = uuid.UUID(
    "8db4f428-4b61-4e3e-9a69-6af98c0e75b4"
)


def normalize_exact(value: str) -> str:
    """
    Conservative normalization for exact/known-alias matching only.

    This is intentionally NOT fuzzy matching.
    """
    return re.sub(
        r"\s+",
        " ",
        value.strip(),
    ).casefold()


def stable_global_entity_id(
    entity_type: str,
    canonical_name: str,
) -> str:
    key = (
        f"{normalize_exact(entity_type)}|"
        f"{normalize_exact(canonical_name)}"
    )

    return str(
        uuid.uuid5(
            GLOBAL_ENTITY_NAMESPACE,
            key,
        )
    )


@dataclass
class GlobalEntityRecord:
    entity_id: str
    entity_type: str
    canonical_name: str
    region: str | None = None
    aliases: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class EntityResolution:
    entity_type: str
    requested_name: str
    resolved_name: str
    entity_id: str
    status: str
    matched_by: str | None = None
    source_name: str | None = None
    source_url: str | None = None
    region: str | None = None
    aliases: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class GlobalEntityRegistryBridge:
    """
    Compatibility bridge over the existing canonical entity registry store.

    It intentionally uses the SAME global entities.jsonl store rather than
    creating a web-only identity universe.

    Matching policy:
      1. exact canonical name + compatible type
      2. exact known alias + compatible type
      3. unresolved in preview mode
      4. deterministic create in explicit apply mode

    No fuzzy matching.
    """

    def __init__(
        self,
        path: str | Path = "storage/canonical/entities.jsonl",
    ):
        self.path = Path(path)
        self.records = self._load()
        self._reindex()

    def _load(self) -> list[GlobalEntityRecord]:
        if not self.path.exists():
            return []

        records = []

        for line in self.path.read_text(
            encoding="utf-8",
        ).splitlines():
            line = line.strip()

            if not line:
                continue

            raw = json.loads(line)

            entity_id = str(
                raw.get("entity_id")
                or raw.get("id")
                or ""
            ).strip()

            entity_type = str(
                raw.get("entity_type")
                or raw.get("type")
                or raw.get("kind")
                or ""
            ).strip()

            canonical_name = str(
                raw.get("canonical_name")
                or raw.get("name")
                or raw.get("label")
                or ""
            ).strip()

            region = raw.get(
                "region"
            )

            if region is not None:
                region = str(region).strip() or None

            aliases = raw.get(
                "aliases",
                [],
            )

            if isinstance(
                aliases,
                str,
            ):
                aliases = [
                    aliases
                ]

            aliases = [
                str(alias).strip()
                for alias
                in aliases
                if str(alias).strip()
            ]

            metadata = raw.get(
                "metadata",
                {},
            )

            if not isinstance(
                metadata,
                dict,
            ):
                metadata = {}

            if not (
                entity_id
                and canonical_name
            ):
                continue

            records.append(
                GlobalEntityRecord(
                    entity_id=entity_id,
                    entity_type=entity_type,
                    canonical_name=canonical_name,
                    region=region,
                    aliases=aliases,
                    metadata=metadata,
                    raw=raw,
                )
            )

        return records

    def _save_all(self):
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        payload = "\n".join(
            json.dumps(
                record.raw,
                ensure_ascii=False,
            )
            for record in self.records
        )

        if payload:
            payload += "\n"

        tmp = self.path.with_suffix(
            self.path.suffix + ".tmp"
        )

        tmp.write_text(
            payload,
            encoding="utf-8",
        )

        tmp.replace(
            self.path
        )

    def _reindex(self):
        self.by_name = {}
        self.by_alias = {}

        for record in self.records:
            name_key = (
                normalize_exact(
                    record.entity_type
                ),
                normalize_exact(
                    record.canonical_name
                ),
            )

            self.by_name.setdefault(
                name_key,
                record,
            )

            for alias in record.aliases:
                alias_key = (
                    normalize_exact(
                        record.entity_type
                    ),
                    normalize_exact(
                        alias
                    ),
                )

                self.by_alias.setdefault(
                    alias_key,
                    record,
                )

    def _type_candidates(
        self,
        entity_type: str,
    ) -> list[str]:
        """
        Minimal safe compatibility aliases for type labels.

        This is not entity fuzzy matching. It only bridges schema spelling.
        """
        t = normalize_exact(
            entity_type
        )

        mapping = {
            "hydropower_plant": [
                "hydropower_plant",
                "hpp",
                "plant",
            ],
            "electricity_system": [
                "electricity_system",
                "power_system",
            ],
            "global_hydropower_sector": [
                "global_hydropower_sector",
                "sector",
            ],
            "dataset": [
                "dataset",
                "source_dataset",
            ],
            "region": [
                "region",
            ],
            "river": [
                "river",
            ],
            "lake": [
                "lake",
            ],
            "settlement": [
                "settlement",
            ],
            "hydrological_station": [
                "hydrological_station",
                "station",
            ],
        }

        return mapping.get(
            t,
            [
                t
            ],
        )

    def resolve_existing(
        self,
        *,
        entity_type: str,
        name: str,
    ) -> tuple[
        GlobalEntityRecord | None,
        str | None,
    ]:
        normalized_name = normalize_exact(
            name
        )

        for candidate_type in self._type_candidates(
            entity_type
        ):
            key = (
                normalize_exact(
                    candidate_type
                ),
                normalized_name,
            )

            record = self.by_name.get(
                key
            )

            if record:
                return (
                    record,
                    "canonical_name",
                )

            record = self.by_alias.get(
                key
            )

            if record:
                return (
                    record,
                    "alias",
                )

        return (
            None,
            None,
        )

    def preview_resolution(
        self,
        *,
        entity_type: str,
        name: str,
        aliases: list[str] | None = None,
        source_name: str | None = None,
        source_url: str | None = None,
        region: str | None = None,
        metadata: dict | None = None,
    ) -> EntityResolution:
        record, matched_by = (
            self.resolve_existing(
                entity_type=entity_type,
                name=name,
            )
        )

        if record:
            return EntityResolution(
                entity_type=(
                    record.entity_type
                    or entity_type
                ),
                requested_name=name,
                resolved_name=(
                    record.canonical_name
                ),
                entity_id=(
                    record.entity_id
                ),
                status="REUSED",
                matched_by=matched_by,
                source_name=source_name,
                source_url=source_url,
                region=(
                    record.region
                    or (
                        str(region).strip()
                        if region
                        else None
                    )
                ),
                aliases=list(
                    record.aliases
                ),
                metadata=dict(
                    record.metadata
                ),
            )

        return EntityResolution(
            entity_type=entity_type,
            requested_name=name,
            resolved_name=name,
            entity_id=stable_global_entity_id(
                entity_type,
                name,
            ),
            status="WOULD_CREATE",
            matched_by=None,
            source_name=source_name,
            source_url=source_url,
            region=(
                str(region).strip()
                if region
                else None
            ),
            aliases=list(
                aliases
                or []
            ),
            metadata=dict(
                metadata
                or {}
            ),
        )

    def apply_resolution(
        self,
        *,
        entity_type: str,
        name: str,
        aliases: list[str] | None = None,
        source_name: str | None = None,
        source_url: str | None = None,
        region: str | None = None,
        metadata: dict | None = None,
    ) -> EntityResolution:
        preview = self.preview_resolution(
            entity_type=entity_type,
            name=name,
            aliases=aliases,
            source_name=source_name,
            source_url=source_url,
            region=region,
            metadata=metadata,
        )

        if preview.status == "REUSED":
            incoming_region = (
                str(region).strip()
                if region
                else None
            )

            if incoming_region:
                record, _ = self.resolve_existing(
                    entity_type=entity_type,
                    name=name,
                )

                if (
                    record is not None
                    and not record.region
                ):
                    record.region = incoming_region
                    record.raw["region"] = incoming_region
                    self._save_all()
                    preview.region = incoming_region

            return preview

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        raw = {
            "entity_id":
            preview.entity_id,

            "entity_type":
            entity_type,

            "canonical_name":
            name,

            "region":
            preview.region,

            "normalized_name":
            normalize_exact(
                name
            ),

            "aliases":
            sorted(
                {
                    alias.strip()
                    for alias
                    in (
                        aliases
                        or []
                    )
                    if alias.strip()
                    and normalize_exact(
                        alias
                    )
                    != normalize_exact(
                        name
                    )
                }
            ),

            "metadata":
            {
                **(
                    metadata
                    or {}
                ),
                "registered_from":
                "web_pipeline",

                "source_name":
                source_name,

                "source_url":
                source_url,
            },
        }

        with self.path.open(
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(
                json.dumps(
                    raw,
                    ensure_ascii=False,
                )
                + "\n"
            )

        record = GlobalEntityRecord(
            entity_id=(
                preview.entity_id
            ),
            entity_type=(
                entity_type
            ),
            canonical_name=(
                name
            ),
            region=preview.region,
            aliases=raw[
                "aliases"
            ],
            metadata=raw[
                "metadata"
            ],
            raw=raw,
        )

        self.records.append(
            record
        )

        self._reindex()

        preview.status = "CREATED"

        return preview


class WebGlobalEntityResolver:
    def __init__(
        self,
        registry: GlobalEntityRegistryBridge | None = None,
    ):
        self.registry = (
            registry
            or GlobalEntityRegistryBridge()
        )

    def _collect_entity_requests(
        self,
        preview: WebSemanticPreview,
    ) -> list[dict]:
        requests = []
        seen = set()

        for entity in (
            preview.entities
        ):
            key = (
                normalize_exact(
                    entity.entity_type
                ),
                normalize_exact(
                    entity.canonical_name
                ),
            )

            if key in seen:
                continue

            seen.add(
                key
            )

            requests.append(
                {
                    "entity_type":
                    entity.entity_type,

                    "name":
                    entity.canonical_name,

                    "aliases":
                    list(
                        entity.aliases
                    ),

                    "source_name":
                    preview.source_name,

                    "source_url":
                    preview.source_url,

                    "region":
                    entity.region,

                    "metadata":
                    {
                        **entity.metadata,
                        "confidence":
                        entity.confidence,

                        "source_text":
                        entity.source_text,
                    },
                }
            )

        for fact in (
            preview.facts
        ):
            key = (
                normalize_exact(
                    fact.subject_type
                ),
                normalize_exact(
                    fact.subject_name
                ),
            )

            if key in seen:
                continue

            seen.add(
                key
            )

            requests.append(
                {
                    "entity_type":
                    fact.subject_type,

                    "name":
                    fact.subject_name,

                    "aliases":
                    [],

                    "source_name":
                    preview.source_name,

                    "source_url":
                    preview.source_url,

                    "metadata":
                    {
                        "materialized_from":
                        "fact_subject",

                        "confidence":
                        fact.confidence,

                        "source_text":
                        fact.source_text,
                    },
                }
            )

        return requests

    def resolve_preview(
        self,
        preview: WebSemanticPreview,
    ) -> list[
        EntityResolution
    ]:
        return [
            self.registry.preview_resolution(
                **request
            )
            for request
            in self._collect_entity_requests(
                preview
            )
        ]

    def resolve_apply(
        self,
        preview: WebSemanticPreview,
    ) -> list[
        EntityResolution
    ]:
        return [
            self.registry.apply_resolution(
                **request
            )
            for request
            in self._collect_entity_requests(
                preview
            )
        ]

    @staticmethod
    def resolution_map(
        resolutions: list[
            EntityResolution
        ],
    ) -> dict[
        tuple[
            str,
            str,
        ],
        EntityResolution,
    ]:
        return {
            (
                normalize_exact(
                    item.entity_type
                ),
                normalize_exact(
                    item.requested_name
                ),
            ):
            item
            for item
            in resolutions
        }
