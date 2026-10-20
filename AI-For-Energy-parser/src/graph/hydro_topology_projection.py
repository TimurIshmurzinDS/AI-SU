"""Evidence-aware RDF projection for national Kazakhstan hydrography."""

from __future__ import annotations

import hashlib
from typing import Any, Iterable, Protocol
from urllib.parse import quote

from src.graph import vocab
from src.graph.iris import asset_iri, entity_iri
from src.graph.ntriples import triple
from src.scope.hydro_scope import BASIN_IDS


class HydroTopologyStore(Protocol):
    def save(
        self,
        *,
        semantic_triples: set[str],
        provenance_triples: set[str],
    ) -> None: ...


_PROXIMITY_MARKERS = ("NEAREST", "PROXIMITY", "DISTANCE_ONLY")
_ENTITY_PREDICATES = {
    "MONITORS": vocab.MONITORS,
    "INFLOW_TO": vocab.INFLOW_TO,
    "OUTFLOW_FROM": vocab.OUTFLOW_FROM,
    "SPATIAL_REPRESENTATION_OF": vocab.BASE + "spatialRepresentationOf",
}


def _safe(value: object) -> str:
    return quote(str(value), safe="-._~")


def _reference_iri(reference_feature_id: object) -> str:
    return vocab.ID_BASE + "hydro-reference/" + _safe(reference_feature_id)


def _basin_iri(basin_id: object) -> str:
    return vocab.ID_BASE + "water-basin/" + _safe(basin_id)


def _assertion_iri(subject: str, predicate: str, object_: str, row: dict[str, Any]) -> str:
    material = "|".join(
        (
            subject,
            predicate,
            object_,
            str(row.get("source_asset_id") or ""),
            str(row.get("source_version") or ""),
            str(row.get("evidence_type") or ""),
            str(row.get("evidence_method") or ""),
        )
    )
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
    return vocab.ID_BASE + "hydro-assertion/" + digest


def _require_evidence(row: dict[str, Any]) -> None:
    required = ("evidence_type", "evidence_method", "source_asset_id", "source_checksum")
    missing = [key for key in required if not str(row.get(key) or "").strip()]
    if missing:
        raise ValueError(f"Hydro relation has no required evidence: {', '.join(missing)}")
    evidence_method = str(row["evidence_method"]).upper()
    if any(marker in evidence_method for marker in _PROXIMITY_MARKERS):
        raise ValueError("Hydro identity/topology cannot use a proximity-only relation")


def _add_assertion(
    provenance: set[str],
    *,
    subject: str,
    predicate: str,
    object_: str,
    row: dict[str, Any],
) -> None:
    _require_evidence(row)
    assertion = _assertion_iri(subject, predicate, object_, row)
    provenance.update(
        {
            triple(assertion, vocab.TYPE, vocab.CANONICAL_ASSERTION),
            triple(assertion, vocab.RELATION_SUBJECT, subject),
            triple(assertion, vocab.RELATION_PREDICATE, predicate),
            triple(assertion, vocab.RELATION_OBJECT, object_),
            triple(
                assertion,
                vocab.EVIDENCE_TYPE,
                str(row["evidence_type"]).upper(),
                object_is_iri=False,
            ),
            triple(
                assertion,
                vocab.EVIDENCE_METHOD,
                str(row["evidence_method"]).upper(),
                object_is_iri=False,
            ),
            triple(
                assertion,
                vocab.SOURCE_CHECKSUM,
                str(row["source_checksum"]),
                object_is_iri=False,
            ),
            triple(assertion, vocab.WAS_DERIVED_FROM, asset_iri(str(row["source_asset_id"]))),
        }
    )
    if row.get("source_version") not in (None, ""):
        provenance.add(
            triple(
                assertion,
                vocab.SOURCE_VERSION,
                str(row["source_version"]),
                object_is_iri=False,
            )
        )
    for field, predicate in (("valid_from", vocab.VALID_FROM), ("valid_to", vocab.VALID_TO)):
        if row.get(field) not in (None, ""):
            provenance.add(
                triple(
                    assertion,
                    predicate,
                    str(row[field]),
                    object_is_iri=False,
                    datatype=vocab.XSD + "date",
                )
            )


def _relation_row(base: dict[str, Any], *, evidence_type: str, evidence_method: str) -> dict[str, Any]:
    return {
        **base,
        "evidence_type": evidence_type,
        "evidence_method": evidence_method,
    }


def project_hydro_topology(
    rows: Iterable[dict[str, Any]],
    *,
    store: HydroTopologyStore | None = None,
) -> dict[str, int]:
    """Project DWH hydro rows while keeping direct and computed evidence separate."""

    semantic: set[str] = set()
    provenance: set[str] = set()
    counts = {
        "reference_features": 0,
        "basin_relations": 0,
        "topology_relations": 0,
        "entity_relations": 0,
    }

    for row in rows:
        row_type = str(row.get("row_type") or "").upper()
        if row_type == "REFERENCE_FEATURE":
            reference_feature_id = str(row.get("reference_feature_id") or "").strip()
            if not reference_feature_id:
                raise ValueError("Reference feature row has no reference_feature_id")
            subject = _reference_iri(reference_feature_id)
            feature_type = str(row.get("feature_type") or "RIVER_REACH").upper()
            class_iri = {
                "RIVER_REACH": vocab.RIVER_REACH,
                "CATCHMENT": vocab.CATCHMENT,
            }.get(feature_type, vocab.BASE + "HydrologicalFeature")
            semantic.add(triple(subject, vocab.TYPE, class_iri))
            if row.get("feature_name"):
                semantic.add(
                    triple(
                        subject,
                        vocab.LABEL,
                        str(row["feature_name"]),
                        object_is_iri=False,
                    )
                )
            if row.get("source_feature_id") not in (None, ""):
                semantic.add(
                    triple(
                        subject,
                        vocab.ENTITY_ID,
                        str(row["source_feature_id"]),
                        object_is_iri=False,
                    )
                )
            counts["reference_features"] += 1

            for raw_basin_id in row.get("basin_ids") or ():
                basin_id = str(raw_basin_id).strip().upper()
                if basin_id not in BASIN_IDS:
                    raise ValueError(f"Unknown Kazakhstan water basin ID: {basin_id}")
                basin = _basin_iri(basin_id)
                semantic.add(triple(basin, vocab.TYPE, vocab.WATER_MANAGEMENT_BASIN))
                semantic.add(triple(basin, vocab.LABEL, basin_id, object_is_iri=False))
                semantic.add(triple(subject, vocab.WITHIN_BASIN, basin))
                evidence = _relation_row(
                    row,
                    evidence_type="COMPUTED",
                    evidence_method="VALIDATED_SPATIAL_INTERSECTION",
                )
                _add_assertion(
                    provenance,
                    subject=subject,
                    predicate=vocab.WITHIN_BASIN,
                    object_=basin,
                    row=evidence,
                )
                counts["basin_relations"] += 1

        elif row_type == "REACH_EDGE":
            _require_evidence(row)
            upstream = _reference_iri(row.get("upstream_reference_feature_id"))
            downstream = _reference_iri(row.get("downstream_reference_feature_id"))
            relation = str(row.get("relation") or "FLOWS_INTO").upper()
            if relation not in {"FLOWS_INTO", "UPSTREAM_OF"}:
                raise ValueError(f"Unsupported reach-edge relation: {relation}")
            semantic.add(triple(upstream, vocab.UPSTREAM_OF, downstream))
            semantic.add(triple(downstream, vocab.DOWNSTREAM_OF, upstream))
            _add_assertion(
                provenance,
                subject=upstream,
                predicate=vocab.UPSTREAM_OF,
                object_=downstream,
                row=row,
            )
            counts["topology_relations"] += 1

        elif row_type == "ENTITY_RELATION":
            _require_evidence(row)
            relation = str(row.get("relation") or "").upper()
            predicate = _ENTITY_PREDICATES.get(relation)
            if predicate is None:
                raise ValueError(f"Unsupported hydro entity relation: {relation or '<empty>'}")
            subject_id = row.get("subject_id") or row.get("reference_feature_id")
            object_id = row.get("object_id") or row.get("entity_id")
            if not subject_id or not object_id:
                raise ValueError("Hydro entity relation requires subject and object IDs")
            subject = (
                _reference_iri(subject_id)
                if row.get("reference_feature_id") and not row.get("subject_id")
                else entity_iri(str(subject_id))
            )
            object_ = entity_iri(str(object_id))
            semantic.add(triple(subject, predicate, object_))
            _add_assertion(
                provenance,
                subject=subject,
                predicate=predicate,
                object_=object_,
                row=row,
            )
            counts["entity_relations"] += 1
        else:
            raise ValueError(f"Unsupported hydro topology row type: {row_type or '<empty>'}")

    if store is not None:
        store.save(
            semantic_triples=semantic,
            provenance_triples=provenance,
        )
    return {
        **counts,
        "semantic_triples": len(semantic),
        "provenance_triples": len(provenance),
    }
