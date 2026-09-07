from __future__ import annotations

import uuid


NAMESPACE = uuid.UUID(
    "8ca32842-1692-45e0-a8dc-dd2bbac32df7"
)


def stable_relation_candidate_id(
    *,
    source_name: str,
    subject_entity_id: str,
    predicate: str,
    object_entity_id: str,
) -> str:
    payload = "|".join(
        [
            source_name,
            subject_entity_id,
            predicate,
            object_entity_id,
        ]
    )

    return (
        "relcand_"
        + uuid.uuid5(
            NAMESPACE,
            payload,
        ).hex
    )
