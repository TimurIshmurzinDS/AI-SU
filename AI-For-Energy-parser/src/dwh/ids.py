from __future__ import annotations

import hashlib
import uuid


SOURCE_NAMESPACE = uuid.UUID(
    "cff89472-7bb6-49c6-8c73-9cb1a54b45e1"
)

REGION_NAMESPACE = uuid.UUID(
    "05ecff6c-0ad8-4597-a4a8-1d97030de6d2"
)

PARAMETER_NAMESPACE = uuid.UUID(
    "dc5ec2a4-6ed1-4fa4-b653-58f5a82ab8b8"
)


def _uuid5(
    namespace: uuid.UUID,
    value: str,
) -> str:
    return uuid.uuid5(
        namespace,
        value,
    ).hex


def source_id(
    source_name: str | None,
) -> str:
    normalized = (
        str(
            source_name
            or "unknown"
        )
        .strip()
        .casefold()
    )

    return "src_" + _uuid5(
        SOURCE_NAMESPACE,
        normalized,
    )


def region_id(
    region: str | None,
) -> str | None:
    if not region:
        return None

    normalized = (
        str(region)
        .strip()
        .casefold()
    )

    return "reg_" + _uuid5(
        REGION_NAMESPACE,
        normalized,
    )


def parameter_id(
    domain: str,
    parameter: str,
) -> str:
    key = (
        f"{domain.strip().casefold()}."
        f"{parameter.strip().casefold()}"
    )

    return "par_" + _uuid5(
        PARAMETER_NAMESPACE,
        key,
    )


def alias_id(
    *,
    entity_id: str,
    normalized_alias: str,
    asset_id: str | None,
) -> str:
    """
    Stable identifier for an entity alias relation.

    asset_id is intentionally nullable:
    - NULL means registry/global alias;
    - concrete asset_id means provenance-specific spelling.
    """
    raw = "|".join(
        [
            entity_id,
            normalized_alias,
            asset_id or "",
        ]
    )

    digest = hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()

    return "alias_" + digest[:32]
