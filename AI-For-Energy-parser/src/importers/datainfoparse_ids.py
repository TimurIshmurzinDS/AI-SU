from __future__ import annotations

import uuid

ASSERTION_NAMESPACE = uuid.UUID(
    "15994fac-84d2-48d2-b7cb-43f16bf68519"
)


def stable_assertion_id(
    relation_id_value: str,
    source_name: str,
) -> str:
    """
    One semantic assertion per canonical relation + source.

    SourceAsset IDs are intentionally excluded because repeated ingestion of
    the same immutable source may create a new technical asset ID.
    """
    payload = "|".join([
        str(relation_id_value or "").strip(),
        str(source_name or "").strip().casefold(),
        "datainfoparse-v14.5k",
    ])
    return (
        "assert_"
        + uuid.uuid5(
            ASSERTION_NAMESPACE,
            payload,
        ).hex
    )
