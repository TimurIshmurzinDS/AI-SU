from __future__ import annotations

import uuid


NAMESPACE = uuid.UUID(
    "cf2c165a-29d1-4e70-9a7b-9d29c3b1042e"
)


def stable_asset_id(
    *,
    source_name: str,
    child_url: str,
    sha256: str,
) -> str:
    payload = "|".join(
        [
            source_name,
            child_url,
            sha256,
        ]
    )

    return (
        "webasset_"
        + uuid.uuid5(
            NAMESPACE,
            payload,
        ).hex
    )


def stable_lineage_id(
    *,
    parent_url: str,
    child_asset_id: str,
) -> str:
    payload = "|".join(
        [
            parent_url,
            child_asset_id,
        ]
    )

    return (
        "lineage_"
        + uuid.uuid5(
            NAMESPACE,
            payload,
        ).hex
    )
