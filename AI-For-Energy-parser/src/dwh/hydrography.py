"""Versioned DWH publication for Kazakhstan reference hydrography."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.scope.hydro_scope import BASIN_IDS


_PROXIMITY_IDENTITY_MARKERS = ("NEAREST", "PROXIMITY", "DISTANCE_ONLY")


def _stable_id(prefix: str, *parts: object) -> str:
    material = "|".join(str(part or "").strip() for part in parts)
    return f"{prefix}_{hashlib.sha256(material.encode('utf-8')).hexdigest()[:32]}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _properties(feature: dict[str, Any]) -> dict[str, Any]:
    return dict(feature.get("properties") or {})


def _source_feature_id(feature: dict[str, Any]) -> str:
    properties = _properties(feature)
    for key in ("source_feature_id", "HYRIV_ID", "HYLAK_ID", "HYBAS_ID", "id"):
        value = properties.get(key)
        if value not in (None, ""):
            return str(value).strip()
    value = feature.get("id")
    return str(value).strip() if value not in (None, "") else ""


@dataclass(frozen=True)
class PreparedHydrographyPublication:
    publication_id: str
    source_asset_id: str
    source_checksum: str
    source_version: str
    valid_from: str | None
    valid_to: str | None
    is_complete_snapshot: bool
    basins: tuple[dict[str, Any], ...]
    reference_features: tuple[dict[str, Any], ...]
    feature_basins: tuple[dict[str, Any], ...]
    feature_entities: tuple[dict[str, Any], ...]
    reach_edges: tuple[dict[str, Any], ...]


def _prepare_basins(
    features: Iterable[dict[str, Any]],
    *,
    publication_id: str,
    source_asset_id: str,
    source_checksum: str,
    source_version: str,
    valid_from: str | None,
    valid_to: str | None,
) -> tuple[dict[str, Any], ...]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for feature in features:
        properties = _properties(feature)
        basin_id = str(properties.get("basin_id") or "").strip().upper()
        if basin_id not in BASIN_IDS:
            raise ValueError(f"Unknown Kazakhstan water basin ID: {basin_id or '<empty>'}")
        if basin_id in seen:
            raise ValueError(f"Duplicate basin in publication: {basin_id}")
        seen.add(basin_id)
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            raise ValueError(f"Basin {basin_id} has no source geometry")
        rows.append(
            {
                "basin_version_id": _stable_id(
                    "basinver", source_asset_id, source_version, basin_id
                ),
                "basin_id": basin_id,
                "basin_name": str(properties.get("name") or basin_id),
                "aliases": list(properties.get("aliases") or []),
                "geometry": copy.deepcopy(geometry),
                "publication_id": publication_id,
                "source_asset_id": source_asset_id,
                "source_checksum": source_checksum,
                "source_version": source_version,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "publication_status": "VALIDATED",
                "metadata": {
                    key: copy.deepcopy(value)
                    for key, value in properties.items()
                    if key not in {"basin_id", "name", "aliases"}
                },
            }
        )
    return tuple(rows)


def prepare_hydrography_publication(
    publication: dict[str, Any],
) -> PreparedHydrographyPublication:
    """Validate and compile source features without inventing entity identity."""

    if publication.get("review_status") != "VALIDATED":
        raise ValueError("Hydrography publication must be VALIDATED")
    publication_id = str(publication.get("publication_id") or "").strip()
    source_asset_id = str(publication.get("source_asset_id") or "").strip()
    source_checksum = str(publication.get("source_checksum") or "").strip()
    source_version = str(publication.get("source_version") or "").strip()
    if not all((publication_id, source_asset_id, source_checksum, source_version)):
        raise ValueError("Publication ID, source asset, checksum, and version are required")

    valid_from = publication.get("valid_from")
    valid_to = publication.get("valid_to")
    basins = _prepare_basins(
        publication.get("basins") or (),
        publication_id=publication_id,
        source_asset_id=source_asset_id,
        source_checksum=source_checksum,
        source_version=source_version,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    basin_versions = {row["basin_id"]: row["basin_version_id"] for row in basins}

    reference_features: list[dict[str, Any]] = []
    feature_basins: list[dict[str, Any]] = []
    feature_entities: list[dict[str, Any]] = []
    source_to_reference: dict[str, str] = {}

    for feature in publication.get("reaches") or ():
        properties = _properties(feature)
        source_feature_id = _source_feature_id(feature)
        if not source_feature_id:
            raise ValueError("Every reference feature requires a stable source feature ID")
        if source_feature_id in source_to_reference:
            raise ValueError(f"Duplicate source feature ID: {source_feature_id}")
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            raise ValueError(f"Reference feature {source_feature_id} has no source geometry")

        reference_feature_id = _stable_id(
            "hydroref", source_asset_id, source_version, source_feature_id
        )
        source_to_reference[source_feature_id] = reference_feature_id
        canonical_entity_id = str(properties.get("canonical_entity_id") or "").strip() or None
        evidence_method = str(properties.get("identity_evidence_method") or "").strip().upper()
        if canonical_entity_id and any(
            marker in evidence_method for marker in _PROXIMITY_IDENTITY_MARKERS
        ):
            raise ValueError(
                f"Reference feature {source_feature_id} uses a proximity-only identity link"
            )
        if canonical_entity_id and not evidence_method:
            raise ValueError(
                f"Reference feature {source_feature_id} identity link has no evidence method"
            )

        memberships = list(properties.get("basin_memberships") or [])
        for membership in memberships:
            basin_id = str(membership.get("basin_id") or "").strip().upper()
            if basin_id not in basin_versions:
                raise ValueError(
                    f"Reference feature {source_feature_id} points to unpublished basin {basin_id}"
                )
            feature_basins.append(
                {
                    "reference_feature_id": reference_feature_id,
                    "basin_version_id": basin_versions[basin_id],
                    "basin_id": basin_id,
                    "overlap_ratio": float(membership.get("overlap_ratio", 0.0)),
                    "spatial_predicate": str(
                        membership.get("spatial_predicate") or "intersects"
                    ),
                    "ambiguous": bool(membership.get("ambiguous", False)),
                    "evidence": copy.deepcopy(membership.get("evidence") or {}),
                }
            )

        identity_status = "RESOLVED" if canonical_entity_id else "UNRESOLVED"
        reference_features.append(
            {
                "reference_feature_id": reference_feature_id,
                "source_feature_id": source_feature_id,
                "feature_type": str(properties.get("feature_type") or "RIVER_REACH"),
                "feature_name": str(properties.get("name") or "").strip() or None,
                "geometry": copy.deepcopy(geometry),
                "geometry_crs": str(publication.get("geometry_crs") or "EPSG:4326"),
                "publication_id": publication_id,
                "source_asset_id": source_asset_id,
                "source_checksum": source_checksum,
                "source_version": source_version,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "publication_status": "VALIDATED",
                "is_active": True,
                "canonical_entity_id": canonical_entity_id,
                "identity_status": identity_status,
                "replaces_reference_feature_id": properties.get(
                    "replaces_reference_feature_id"
                ),
                "metadata": {
                    key: copy.deepcopy(value)
                    for key, value in properties.items()
                    if key
                    not in {
                        "canonical_entity_id",
                        "basin_memberships",
                        "identity_evidence_type",
                        "identity_evidence_method",
                    }
                },
            }
        )
        if canonical_entity_id:
            feature_entities.append(
                {
                    "reference_feature_id": reference_feature_id,
                    "entity_id": canonical_entity_id,
                    "relation": "SPATIAL_REPRESENTATION_OF",
                    "evidence_type": str(
                        properties.get("identity_evidence_type") or "DIRECT"
                    ).upper(),
                    "evidence_method": evidence_method,
                    "source_asset_id": source_asset_id,
                    "source_checksum": source_checksum,
                    "valid_from": valid_from,
                    "valid_to": valid_to,
                    "metadata": {},
                }
            )

    reach_edges: list[dict[str, Any]] = []
    for edge in publication.get("edges") or ():
        upstream_source_id = str(edge.get("upstream_source_feature_id") or "").strip()
        downstream_source_id = str(edge.get("downstream_source_feature_id") or "").strip()
        if upstream_source_id not in source_to_reference or downstream_source_id not in source_to_reference:
            raise ValueError("Reach edge references a feature outside this publication")
        evidence_method = str(edge.get("evidence_method") or "").strip().upper()
        if not evidence_method or any(
            marker in evidence_method for marker in _PROXIMITY_IDENTITY_MARKERS
        ):
            raise ValueError("Reach topology requires non-proximity source evidence")
        reach_edges.append(
            {
                "edge_id": _stable_id(
                    "hydroedge",
                    source_asset_id,
                    source_version,
                    upstream_source_id,
                    downstream_source_id,
                    edge.get("relation") or "FLOWS_INTO",
                ),
                "upstream_reference_feature_id": source_to_reference[upstream_source_id],
                "downstream_reference_feature_id": source_to_reference[downstream_source_id],
                "relation": str(edge.get("relation") or "FLOWS_INTO"),
                "evidence_type": str(edge.get("evidence_type") or "DIRECT").upper(),
                "evidence_method": evidence_method,
                "source_asset_id": source_asset_id,
                "source_checksum": source_checksum,
                "source_version": source_version,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "metadata": copy.deepcopy(edge.get("metadata") or {}),
            }
        )

    return PreparedHydrographyPublication(
        publication_id=publication_id,
        source_asset_id=source_asset_id,
        source_checksum=source_checksum,
        source_version=source_version,
        valid_from=valid_from,
        valid_to=valid_to,
        is_complete_snapshot=bool(publication.get("is_complete_snapshot", False)),
        basins=basins,
        reference_features=tuple(reference_features),
        feature_basins=tuple(feature_basins),
        feature_entities=tuple(feature_entities),
        reach_edges=tuple(reach_edges),
    )


def _upsert_prepared(cur, prepared: PreparedHydrographyPublication) -> None:
    for row in prepared.basins:
        cur.execute(
            """
            INSERT INTO dim_water_basin (
                basin_version_id, basin_id, basin_name, aliases, geometry_json,
                publication_id, source_asset_id, source_checksum, source_version,
                valid_from, valid_to, publication_status, is_active, metadata
            ) VALUES (
                %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s,
                %s, %s, %s, TRUE, %s::jsonb
            )
            ON CONFLICT (basin_version_id) DO UPDATE SET
                basin_name = EXCLUDED.basin_name,
                aliases = EXCLUDED.aliases,
                geometry_json = EXCLUDED.geometry_json,
                valid_from = EXCLUDED.valid_from,
                valid_to = EXCLUDED.valid_to,
                publication_status = EXCLUDED.publication_status,
                is_active = TRUE,
                metadata = EXCLUDED.metadata,
                updated_at = NOW()
            """,
            (
                row["basin_version_id"], row["basin_id"], row["basin_name"],
                _json(row["aliases"]), _json(row["geometry"]), row["publication_id"],
                row["source_asset_id"], row["source_checksum"], row["source_version"],
                row["valid_from"], row["valid_to"], row["publication_status"],
                _json(row["metadata"]),
            ),
        )

    for row in prepared.reference_features:
        cur.execute(
            """
            INSERT INTO dim_hydro_reference_feature (
                reference_feature_id, source_feature_id, feature_type, feature_name,
                geometry_json, geometry_crs, publication_id, source_asset_id,
                source_checksum, source_version, valid_from, valid_to,
                publication_status, is_active, identity_status,
                replaces_reference_feature_id, metadata
            ) VALUES (
                %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s,
                %s, %s, %s, TRUE, %s, %s, %s::jsonb
            )
            ON CONFLICT (reference_feature_id) DO UPDATE SET
                feature_type = EXCLUDED.feature_type,
                feature_name = EXCLUDED.feature_name,
                geometry_json = EXCLUDED.geometry_json,
                geometry_crs = EXCLUDED.geometry_crs,
                valid_from = EXCLUDED.valid_from,
                valid_to = EXCLUDED.valid_to,
                publication_status = EXCLUDED.publication_status,
                is_active = TRUE,
                identity_status = EXCLUDED.identity_status,
                replaces_reference_feature_id = EXCLUDED.replaces_reference_feature_id,
                metadata = EXCLUDED.metadata,
                updated_at = NOW()
            """,
            (
                row["reference_feature_id"], row["source_feature_id"],
                row["feature_type"], row["feature_name"], _json(row["geometry"]),
                row["geometry_crs"], row["publication_id"], row["source_asset_id"],
                row["source_checksum"], row["source_version"], row["valid_from"],
                row["valid_to"], row["publication_status"], row["identity_status"],
                row["replaces_reference_feature_id"], _json(row["metadata"]),
            ),
        )

    for row in prepared.feature_basins:
        cur.execute(
            """
            INSERT INTO bridge_hydro_feature_basin (
                reference_feature_id, basin_version_id, basin_id, overlap_ratio,
                spatial_predicate, ambiguous, evidence
            ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (reference_feature_id, basin_version_id) DO UPDATE SET
                overlap_ratio = EXCLUDED.overlap_ratio,
                spatial_predicate = EXCLUDED.spatial_predicate,
                ambiguous = EXCLUDED.ambiguous,
                evidence = EXCLUDED.evidence
            """,
            (
                row["reference_feature_id"], row["basin_version_id"], row["basin_id"],
                row["overlap_ratio"], row["spatial_predicate"], row["ambiguous"],
                _json(row["evidence"]),
            ),
        )

    for row in prepared.feature_entities:
        cur.execute(
            """
            INSERT INTO bridge_hydro_feature_entity (
                reference_feature_id, entity_id, relation, evidence_type,
                evidence_method, source_asset_id, source_checksum,
                valid_from, valid_to, metadata
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (reference_feature_id, entity_id, relation) DO UPDATE SET
                evidence_type = EXCLUDED.evidence_type,
                evidence_method = EXCLUDED.evidence_method,
                source_asset_id = EXCLUDED.source_asset_id,
                source_checksum = EXCLUDED.source_checksum,
                valid_from = EXCLUDED.valid_from,
                valid_to = EXCLUDED.valid_to,
                metadata = EXCLUDED.metadata
            """,
            (
                row["reference_feature_id"], row["entity_id"], row["relation"],
                row["evidence_type"], row["evidence_method"], row["source_asset_id"],
                row["source_checksum"], row["valid_from"], row["valid_to"],
                _json(row["metadata"]),
            ),
        )

    for row in prepared.reach_edges:
        cur.execute(
            """
            INSERT INTO fact_hydro_reach_edge (
                edge_id, upstream_reference_feature_id,
                downstream_reference_feature_id, relation, evidence_type,
                evidence_method, source_asset_id, source_checksum, source_version,
                valid_from, valid_to, metadata
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (edge_id) DO UPDATE SET
                evidence_type = EXCLUDED.evidence_type,
                evidence_method = EXCLUDED.evidence_method,
                valid_from = EXCLUDED.valid_from,
                valid_to = EXCLUDED.valid_to,
                metadata = EXCLUDED.metadata
            """,
            (
                row["edge_id"], row["upstream_reference_feature_id"],
                row["downstream_reference_feature_id"], row["relation"],
                row["evidence_type"], row["evidence_method"], row["source_asset_id"],
                row["source_checksum"], row["source_version"], row["valid_from"],
                row["valid_to"], _json(row["metadata"]),
            ),
        )

    if prepared.is_complete_snapshot:
        cur.execute(
            """
            UPDATE dim_hydro_reference_feature
            SET is_active = FALSE, updated_at = NOW()
            WHERE source_asset_id = %s
              AND source_version <> %s
              AND is_active = TRUE
            """,
            (prepared.source_asset_id, prepared.source_version),
        )
        cur.execute(
            """
            UPDATE dim_water_basin
            SET is_active = FALSE, updated_at = NOW()
            WHERE source_asset_id = %s
              AND source_version <> %s
              AND is_active = TRUE
            """,
            (prepared.source_asset_id, prepared.source_version),
        )


def load_hydrography_publication(
    publication: dict[str, Any],
    config: DWHConfig | None = None,
) -> dict[str, int]:
    """Idempotently load one validated, versioned hydrography publication."""

    prepared = prepare_hydrography_publication(publication)
    config = config or DWHConfig.from_env()
    with connect(config) as conn:
        try:
            with conn.cursor() as cur:
                _upsert_prepared(cur, prepared)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return {
        "basins": len(prepared.basins),
        "reference_features": len(prepared.reference_features),
        "feature_basin_links": len(prepared.feature_basins),
        "feature_entity_links": len(prepared.feature_entities),
        "reach_edges": len(prepared.reach_edges),
        "unresolved_features": sum(
            row["identity_status"] == "UNRESOLVED"
            for row in prepared.reference_features
        ),
    }
