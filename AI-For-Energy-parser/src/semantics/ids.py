from __future__ import annotations

import uuid


RELATION_NAMESPACE = uuid.UUID(
    "0c65f3f9-213d-4b0b-bc34-57b1d73d4143"
)

ASSERTION_NAMESPACE = uuid.UUID(
    "bad25038-76af-495e-b430-0a947eb7eca0"
)


def relation_id(
    *,
    subject_entity_id: str,
    predicate: str,
    object_entity_id: str,
) -> str:
    identity = "|".join(
        [
            subject_entity_id,
            predicate.strip().upper(),
            object_entity_id,
        ]
    )

    return "rel_" + uuid.uuid5(
        RELATION_NAMESPACE,
        identity,
    ).hex


def assertion_id(
    *,
    relation_id_value: str,
    asset_id: str,
    source_name: str | None,
) -> str:
    identity = "|".join(
        [
            relation_id_value,
            asset_id,
            str(
                source_name
                or ""
            )
            .strip()
            .casefold(),
        ]
    )

    return "assert_" + uuid.uuid5(
        ASSERTION_NAMESPACE,
        identity,
    ).hex
