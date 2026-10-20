from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from src.canonical.entity_registry import EntityRegistry
from src.canonical.models import CanonicalEntity
from src.canonical.normalization import normalized_entity_name
from src.canonical.schema import CANONICAL_PARAMETERS
from src.canonical.store import CanonicalStore
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.ids import (
    alias_id,
    parameter_id,
    region_id,
    source_id,
)
from src.dwh.hydrography import load_hydrography_publication as load_hydrography_snapshot
from src.dwh.schema import (
    MIGRATION_SQL,
    SCHEMA_SQL,
)
from src.dwh.value_codec import split_value
from src.storage.catalog import AssetCatalog


def _json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        default=str,
    )


def _enumish(value):
    if value is None:
        return None

    raw = getattr(
        value,
        "value",
        value,
    )

    return str(raw)


def _dwh_only_entity_for_fact(fact) -> CanonicalEntity:
    """Preserve general DWH history when app-scope cleanup hid an entity.

    Canonical fact snapshots are immutable historical evidence.  A foreign or
    out-of-basin entity may intentionally be absent from the application
    Canonical/Graph projection, but that must not make its fact unloadable into
    the general warehouse.
    """
    metadata = dict(getattr(fact, "metadata", {}) or {})
    raw_name = str(
        metadata.get("source_entity_raw")
        or getattr(fact, "entity_id", "")
    ).strip()
    region = str(getattr(fact, "region", "") or "").strip()
    if region.casefold() in {"", "unknown", "none", "null"}:
        region = None
    return CanonicalEntity(
        entity_id=fact.entity_id,
        entity_type=fact.entity_type,
        canonical_name=raw_name,
        normalized_name=normalized_entity_name(raw_name),
        region=region,
        aliases=[],
        source_refs=[],
        metadata={
            "dwh_only": True,
            "human_graph_hidden": True,
            "reason": "canonical_entity_outside_application_scope",
            "source_entity_raw": raw_name,
        },
    )


def _dateish(value):
    if value is None:
        return None
    return value


def _asset_metadata(asset) -> dict:
    if hasattr(
        asset,
        "model_dump",
    ):
        payload = asset.model_dump(
            mode="json"
        )
    elif hasattr(
        asset,
        "dict",
    ):
        payload = asset.dict()
    else:
        return {}

    for key in [
        "asset_id",
        "source_name",
        "source_url",
        "publication_date",
        "region_hint",
        "original_filename",
        "detected_format",
        "detected_mime_type",
        "sha256",
        "bronze_path",
        "retrieved_at",
    ]:
        payload.pop(
            key,
            None,
        )

    return payload


@dataclass
class LoadResult:
    asset_id: str
    source_name: str
    canonical_facts: int
    loaded_facts: int
    loaded_entities: int
    loaded_provenance: int
    status: str = "ok"
    message: str = ""


class DWHLoader:
    def __init__(
        self,
        config: DWHConfig | None = None,
    ):
        self.config = (
            config
            or DWHConfig.from_env()
        )
        self.catalog = AssetCatalog()
        self.canonical = CanonicalStore()
        self.entities = EntityRegistry()
        self._known_dwh_documents: dict[str, bool] = {}
        self._loaded_entity_dimensions: set[str] = set()

    def init_schema(self):
        with connect(
            self.config
        ) as conn:
            with conn.cursor() as cur:
                # Create the base schema first. This is required for fresh
                # installations where migration target tables do not exist yet.
                cur.execute(
                    SCHEMA_SQL
                )
                # Then upgrade legacy installations. CREATE TABLE IF NOT EXISTS
                # above is non-destructive for existing V10/V11 databases.
                cur.execute(
                    MIGRATION_SQL
                )
            conn.commit()

    def load_hydrography_publication(self, publication: dict[str, Any]) -> dict[str, int]:
        """Load a validated national hydrography snapshot using this DWH config."""

        return load_hydrography_snapshot(publication, config=self.config)

    def load_asset(
        self,
        asset_id: str,
    ) -> LoadResult:
        asset = self.catalog.find_asset(
            asset_id
        )

        facts = self.canonical.load_asset(
            asset_id
        )

        source_name = (
            getattr(
                asset,
                "source_name",
                None,
            )
            or "unknown"
        )

        src_id = source_id(
            source_name
        )

        reg_id = region_id(
            getattr(
                asset,
                "region_hint",
                None,
            )
        )

        # Preserve source/document lineage even when validation/canonicalization
        # produced zero canonical facts.
        if not facts:
            with connect(
                self.config
            ) as conn:
                try:
                    with conn.cursor() as cur:
                        self._upsert_source(
                            cur,
                            source_name=source_name,
                            source_id_value=src_id,
                            source_url=getattr(
                                asset,
                                "source_url",
                                None,
                            ),
                        )

                        if reg_id:
                            self._upsert_region(
                                cur,
                                region_id_value=reg_id,
                                region_name=(
                                    getattr(
                                        asset,
                                        "region_hint",
                                        None,
                                    )
                                    or "Unknown"
                                ),
                            )

                        self._upsert_document(
                            cur,
                            asset=asset,
                            source_id_value=src_id,
                            region_id_value=reg_id,
                        )

                        self._insert_load_log(
                            cur,
                            asset_id=asset_id,
                            source_name=source_name,
                            status="skipped",
                            canonical_fact_count=0,
                            loaded_fact_count=0,
                            loaded_entity_count=0,
                            message=(
                                "No canonical facts; "
                                "document lineage preserved."
                            ),
                        )

                    conn.commit()

                except Exception:
                    conn.rollback()
                    raise

            return LoadResult(
                asset_id=asset_id,
                source_name=source_name,
                canonical_facts=0,
                loaded_facts=0,
                loaded_entities=0,
                loaded_provenance=0,
                status="skipped",
                message=(
                    "No canonical facts; "
                    "document lineage preserved."
                ),
            )

        entity_map = {
            entity.entity_id: entity
            for entity in self.entities.all()
        }

        loaded_entities = set()
        dimension_entities_this_asset: set[str] = set()
        loaded_facts = 0
        loaded_provenance = 0

        with connect(
            self.config
        ) as conn:
            try:
                with conn.cursor() as cur:
                    self._upsert_source(
                        cur,
                        source_name=source_name,
                        source_id_value=src_id,
                        source_url=getattr(
                            asset,
                            "source_url",
                            None,
                        ),
                    )

                    if reg_id:
                        self._upsert_region(
                            cur,
                            region_id_value=reg_id,
                            region_name=(
                                getattr(
                                    asset,
                                    "region_hint",
                                    None,
                                )
                                or "Unknown"
                            ),
                        )

                    self._upsert_document(
                        cur,
                        asset=asset,
                        source_id_value=src_id,
                        region_id_value=reg_id,
                    )

                    for fact in facts:
                        entity = entity_map.get(
                            fact.entity_id
                        )

                        if entity is None:
                            entity = _dwh_only_entity_for_fact(fact)

                        # One asset commonly carries 4-6 parameters for the
                        # same station.  Entity and alias dimensions are
                        # invariant within this transaction; repeating their
                        # upsert for every fact becomes quadratic after a
                        # station accumulates hundreds of source references.
                        if (
                            entity.entity_id not in self._loaded_entity_dimensions
                            and entity.entity_id not in dimension_entities_this_asset
                        ):
                            entity_reg_id = region_id(entity.region)
                            if entity_reg_id:
                                self._upsert_region(
                                    cur,
                                    region_id_value=entity_reg_id,
                                    region_name=(entity.region or "Unknown"),
                                )
                            self._upsert_entity(
                                cur,
                                entity=entity,
                                region_id_value=entity_reg_id,
                            )
                            self._upsert_aliases(
                                cur,
                                entity=entity,
                                source_id_value=src_id,
                            )
                            dimension_entities_this_asset.add(entity.entity_id)
                        loaded_entities.add(entity.entity_id)

                        param_id = parameter_id(
                            fact.domain,
                            fact.parameter,
                        )

                        self._upsert_parameter(
                            cur,
                            fact=fact,
                            parameter_id_value=param_id,
                        )

                        fact_reg_id = region_id(
                            fact.region
                        )

                        if fact_reg_id:
                            self._upsert_region(
                                cur,
                                region_id_value=fact_reg_id,
                                region_name=(
                                    fact.region
                                    or "Unknown"
                                ),
                            )

                        self._upsert_fact(
                            cur,
                            fact=fact,
                            parameter_id_value=param_id,
                            region_id_value=fact_reg_id,
                        )

                        loaded_facts += 1

                        for source in fact.sources:
                            provenance_source_name = (
                                source.source_name
                                or source_name
                            )

                            provenance_source_id = source_id(
                                provenance_source_name
                            )

                            self._upsert_source(
                                cur,
                                source_name=provenance_source_name,
                                source_id_value=provenance_source_id,
                                source_url=None,
                            )

                            # Future canonical merges may carry provenance from
                            # another source asset. Ensure its dimension exists.
                            if source.asset_id != asset.asset_id:
                                linked_asset = self.catalog.find_asset(
                                    source.asset_id
                                )

                                linked_source_name = (
                                    getattr(
                                        linked_asset,
                                        "source_name",
                                        None,
                                    )
                                    or "unknown"
                                )

                                linked_source_id = source_id(
                                    linked_source_name
                                )

                                self._upsert_source(
                                    cur,
                                    source_name=linked_source_name,
                                    source_id_value=linked_source_id,
                                    source_url=getattr(
                                        linked_asset,
                                        "source_url",
                                        None,
                                    ),
                                )

                                linked_reg_id = region_id(
                                    getattr(
                                        linked_asset,
                                        "region_hint",
                                        None,
                                    )
                                )

                                if linked_reg_id:
                                    self._upsert_region(
                                        cur,
                                        region_id_value=linked_reg_id,
                                        region_name=(
                                            getattr(
                                                linked_asset,
                                                "region_hint",
                                                None,
                                            )
                                            or "Unknown"
                                        ),
                                    )

                                self._upsert_document(
                                    cur,
                                    asset=linked_asset,
                                    source_id_value=linked_source_id,
                                    region_id_value=linked_reg_id,
                                )

                            for evidence_id in source.evidence_ids:
                                self._upsert_provenance(
                                    cur,
                                    canonical_fact_id=(
                                        fact.canonical_fact_id
                                    ),
                                    asset_id=source.asset_id,
                                    source_id_value=(
                                        provenance_source_id
                                    ),
                                    evidence_id=evidence_id,
                                    validation_score=(
                                        source.validation_score
                                    ),
                                )

                                loaded_provenance += 1

                    self._insert_load_log(
                        cur,
                        asset_id=asset_id,
                        source_name=source_name,
                        status="ok",
                        canonical_fact_count=len(facts),
                        loaded_fact_count=loaded_facts,
                        loaded_entity_count=len(
                            loaded_entities
                        ),
                        message="",
                    )

                conn.commit()
                self._loaded_entity_dimensions.update(dimension_entities_this_asset)

            except Exception:
                conn.rollback()
                raise

        return LoadResult(
            asset_id=asset_id,
            source_name=source_name,
            canonical_facts=len(facts),
            loaded_facts=loaded_facts,
            loaded_entities=len(
                loaded_entities
            ),
            loaded_provenance=(
                loaded_provenance
            ),
        )


    def _upsert_source(
        self,
        cur,
        *,
        source_name: str,
        source_id_value: str,
        source_url: str | None,
    ):
        base_url = None

        if source_url:
            try:
                from urllib.parse import urlparse

                parsed = urlparse(
                    source_url
                )

                if (
                    parsed.scheme
                    and parsed.netloc
                ):
                    base_url = (
                        f"{parsed.scheme}://"
                        f"{parsed.netloc}"
                    )
            except Exception:
                pass

        cur.execute(
            """
            INSERT INTO dim_source (
                source_id,
                source_name,
                base_url
            )
            VALUES (%s, %s, %s)
            ON CONFLICT (source_id)
            DO UPDATE SET
                source_name = EXCLUDED.source_name,
                base_url = COALESCE(
                    EXCLUDED.base_url,
                    dim_source.base_url
                ),
                updated_at = NOW()
            """,
            (
                source_id_value,
                source_name,
                base_url,
            ),
        )

    def _upsert_region(
        self,
        cur,
        *,
        region_id_value: str,
        region_name: str,
    ):
        cur.execute(
            """
            INSERT INTO dim_region (
                region_id,
                region_name,
                country_code
            )
            VALUES (%s, %s, 'KZ')
            ON CONFLICT (region_id)
            DO UPDATE SET
                region_name = EXCLUDED.region_name
            """,
            (
                region_id_value,
                region_name,
            ),
        )

    def _upsert_document(
        self,
        cur,
        *,
        asset,
        source_id_value: str,
        region_id_value: str | None,
    ):
        cur.execute(
            """
            INSERT INTO dim_document (
                asset_id,
                source_id,
                region_id,
                original_filename,
                source_url,
                publication_date,
                detected_format,
                detected_mime_type,
                sha256,
                bronze_path,
                retrieved_at,
                metadata
            )
            VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s::jsonb
            )
            ON CONFLICT (asset_id)
            DO UPDATE SET
                source_id = EXCLUDED.source_id,
                region_id = EXCLUDED.region_id,
                original_filename = EXCLUDED.original_filename,
                source_url = EXCLUDED.source_url,
                publication_date = EXCLUDED.publication_date,
                detected_format = EXCLUDED.detected_format,
                detected_mime_type = EXCLUDED.detected_mime_type,
                sha256 = EXCLUDED.sha256,
                bronze_path = EXCLUDED.bronze_path,
                retrieved_at = EXCLUDED.retrieved_at,
                metadata = EXCLUDED.metadata,
                updated_at = NOW()
            """,
            (
                asset.asset_id,
                source_id_value,
                region_id_value,
                getattr(
                    asset,
                    "original_filename",
                    None,
                ),
                getattr(
                    asset,
                    "source_url",
                    None,
                ),
                _dateish(
                    getattr(
                        asset,
                        "publication_date",
                        None,
                    )
                ),
                _enumish(
                    getattr(
                        asset,
                        "detected_format",
                        None,
                    )
                ),
                getattr(
                    asset,
                    "detected_mime_type",
                    None,
                ),
                getattr(
                    asset,
                    "sha256",
                    None,
                ),
                str(
                    getattr(
                        asset,
                        "bronze_path",
                        "",
                    )
                    or ""
                )
                or None,
                getattr(
                    asset,
                    "retrieved_at",
                    None,
                ),
                _json(
                    _asset_metadata(
                        asset
                    )
                ),
            ),
        )

    def _upsert_entity(
        self,
        cur,
        *,
        entity,
        region_id_value: str | None,
    ):
        cur.execute(
            """
            INSERT INTO dim_entity (
                entity_id,
                entity_type,
                canonical_name,
                normalized_name,
                region_id,
                status,
                metadata
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s::jsonb
            )
            ON CONFLICT (entity_id)
            DO UPDATE SET
                entity_type = EXCLUDED.entity_type,
                canonical_name = EXCLUDED.canonical_name,
                normalized_name = EXCLUDED.normalized_name,
                region_id = EXCLUDED.region_id,
                status = EXCLUDED.status,
                metadata = EXCLUDED.metadata,
                updated_at = NOW()
            """,
            (
                entity.entity_id,
                entity.entity_type,
                entity.canonical_name,
                entity.normalized_name,
                region_id_value,
                entity.status,
                _json(
                    entity.metadata
                ),
            ),
        )

    def _upsert_aliases(
        self,
        cur,
        *,
        entity,
        source_id_value: str,
    ):
        aliases_with_asset = [
            (
                entity.canonical_name,
                None,
            )
        ]

        for alias in entity.aliases:
            aliases_with_asset.append(
                (
                    alias,
                    None,
                )
            )

        for ref in entity.source_refs:
            aliases_with_asset.append(
                (
                    ref.raw_name,
                    ref.asset_id,
                )
            )

        seen = set()

        for alias, asset_id_value in (
            aliases_with_asset
        ):
            # Reference registries may use stable pseudo locators such as
            # ``geonames:1519947``.  They are valid canonical provenance but
            # are not dim_document keys.  Keep the alias while avoiding an
            # invalid FK in the analytical warehouse.
            if asset_id_value:
                exists = self._known_dwh_documents.get(asset_id_value)
                if exists is None:
                    cur.execute(
                        "SELECT EXISTS(SELECT 1 FROM dim_document WHERE asset_id = %s)",
                        (asset_id_value,),
                    )
                    exists = bool(cur.fetchone()[0])
                    self._known_dwh_documents[asset_id_value] = exists
                if not exists:
                    asset_id_value = None
            normalized = (
                normalized_entity_name(
                    alias
                )
            )

            key = (
                normalized,
                asset_id_value,
            )

            if key in seen:
                continue

            seen.add(
                key
            )

            current_alias_id = alias_id(
                entity_id=entity.entity_id,
                normalized_alias=normalized,
                asset_id=asset_id_value,
            )

            cur.execute(
                """
                INSERT INTO bridge_entity_alias (
                    alias_id,
                    entity_id,
                    alias,
                    normalized_alias,
                    source_id,
                    asset_id
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (alias_id)
                DO UPDATE SET
                    alias = EXCLUDED.alias,
                    source_id = EXCLUDED.source_id,
                    asset_id = EXCLUDED.asset_id
                """,
                (
                    current_alias_id,
                    entity.entity_id,
                    alias,
                    normalized,
                    source_id_value,
                    asset_id_value,
                ),
            )

    def _upsert_parameter(
        self,
        cur,
        *,
        fact,
        parameter_id_value: str,
    ):
        schema = (
            CANONICAL_PARAMETERS.get(
                (
                    fact.domain,
                    fact.parameter,
                )
            )
        )

        canonical_unit = (
            schema.unit
            if schema
            else fact.unit
        )

        cur.execute(
            """
            INSERT INTO dim_parameter (
                parameter_id,
                domain,
                parameter_name,
                canonical_unit
            )
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (parameter_id)
            DO UPDATE SET
                domain = EXCLUDED.domain,
                parameter_name = EXCLUDED.parameter_name,
                canonical_unit = EXCLUDED.canonical_unit
            """,
            (
                parameter_id_value,
                fact.domain,
                fact.parameter,
                canonical_unit,
            ),
        )

    def _upsert_fact(
        self,
        cur,
        *,
        fact,
        parameter_id_value: str,
        region_id_value: str | None,
    ):
        (
            value_numeric,
            value_text,
            value_json,
        ) = split_value(
            fact.value
        )

        cur.execute(
            """
            INSERT INTO fact_observation (
                canonical_fact_id,
                entity_id,
                parameter_id,
                region_id,
                observation_date,
                value_numeric,
                value_text,
                value_json,
                unit,
                domain,
                canonical_metadata
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s::jsonb, %s, %s, %s::jsonb
            )
            ON CONFLICT (canonical_fact_id)
            DO UPDATE SET
                entity_id = EXCLUDED.entity_id,
                parameter_id = EXCLUDED.parameter_id,
                region_id = EXCLUDED.region_id,
                observation_date = EXCLUDED.observation_date,
                value_numeric = EXCLUDED.value_numeric,
                value_text = EXCLUDED.value_text,
                value_json = EXCLUDED.value_json,
                unit = EXCLUDED.unit,
                domain = EXCLUDED.domain,
                canonical_metadata = EXCLUDED.canonical_metadata,
                updated_at = NOW()
            """,
            (
                fact.canonical_fact_id,
                fact.entity_id,
                parameter_id_value,
                region_id_value,
                fact.observation_date,
                value_numeric,
                value_text,
                value_json,
                fact.unit,
                fact.domain,
                _json(
                    fact.metadata
                ),
            ),
        )

    def _upsert_provenance(
        self,
        cur,
        *,
        canonical_fact_id: str,
        asset_id: str,
        source_id_value: str,
        evidence_id: str,
        validation_score: float,
    ):
        cur.execute(
            """
            INSERT INTO fact_provenance (
                canonical_fact_id,
                asset_id,
                source_id,
                evidence_id,
                validation_score
            )
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (
                canonical_fact_id,
                asset_id,
                evidence_id
            )
            DO UPDATE SET
                source_id = EXCLUDED.source_id,
                validation_score = EXCLUDED.validation_score
            """,
            (
                canonical_fact_id,
                asset_id,
                source_id_value,
                evidence_id,
                validation_score,
            ),
        )

    def _insert_load_log(
        self,
        cur,
        *,
        asset_id: str,
        source_name: str,
        status: str,
        canonical_fact_count: int,
        loaded_fact_count: int,
        loaded_entity_count: int,
        message: str,
    ):
        cur.execute(
            """
            INSERT INTO dwh_load_log (
                asset_id,
                source_name,
                status,
                canonical_fact_count,
                loaded_fact_count,
                loaded_entity_count,
                message,
                finished_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s
            )
            """,
            (
                asset_id,
                source_name,
                status,
                canonical_fact_count,
                loaded_fact_count,
                loaded_entity_count,
                message,
                datetime.now(
                    timezone.utc
                ),
            ),
        )
