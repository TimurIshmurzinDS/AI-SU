from __future__ import annotations

import hashlib
import uuid


NAMESPACE = uuid.UUID(
    "b131d488-b8a2-47f3-8541-7d10b253b7ae"
)


def stable_id(prefix: str, *parts) -> str:
    payload = "|".join(
        str(part or "")
        for part in parts
    )
    return (
        prefix
        + "_"
        + uuid.uuid5(
            NAMESPACE,
            payload,
        ).hex
    )


def source_id(source_name: str) -> str:
    return stable_id(
        "src",
        "web",
        source_name,
    )


def asset_id(
    source_name: str,
    source_url: str,
) -> str:
    return stable_id(
        "asset",
        "web",
        source_name,
        source_url,
    )


def parameter_id(
    parameter: str,
    unit: str | None,
) -> str:
    return stable_id(
        "param",
        "web",
        parameter,
        unit,
    )


def evidence_id(
    canonical_fact_id: str,
    source_name: str,
) -> str:
    return stable_id(
        "ev",
        "web",
        source_name,
        canonical_fact_id,
    )
