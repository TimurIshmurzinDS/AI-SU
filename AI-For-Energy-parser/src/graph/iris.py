from __future__ import annotations

from urllib.parse import quote

from src.graph.vocab import ID_BASE


def _safe(
    value: str,
) -> str:
    return quote(
        str(value),
        safe="-._~",
    )


def entity_iri(
    entity_id: str,
) -> str:
    return (
        ID_BASE
        + "entity/"
        + _safe(entity_id)
    )


def relation_iri(
    relation_id: str,
) -> str:
    return (
        ID_BASE
        + "relation/"
        + _safe(relation_id)
    )


def assertion_iri(
    assertion_id: str,
) -> str:
    return (
        ID_BASE
        + "assertion/"
        + _safe(assertion_id)
    )


def asset_iri(
    asset_id: str,
) -> str:
    return (
        ID_BASE
        + "asset/"
        + _safe(asset_id)
    )


def evidence_iri(
    evidence_id: str,
) -> str:
    return (
        ID_BASE
        + "evidence/"
        + _safe(evidence_id)
    )
