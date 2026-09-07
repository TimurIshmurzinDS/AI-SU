from __future__ import annotations

import json
import uuid


NAMESPACE = uuid.UUID(
    "3df1a733-fd84-45fb-a7ef-a9fd5db73f10"
)


def stable_uuid(*parts) -> str:
    payload = json.dumps(
        list(parts),
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )

    return str(
        uuid.uuid5(
            NAMESPACE,
            payload,
        )
    )


def stable_candidate_id(
    *,
    source_name: str,
    source_url: str,
    subject_type: str,
    subject_name: str,
    parameter: str,
    value,
    value_text,
    unit,
    observed_date,
    period_year,
    comparator,
) -> str:
    return stable_uuid(
        "web_candidate",
        source_name,
        source_url,
        subject_type,
        subject_name,
        parameter,
        value,
        value_text,
        unit,
        observed_date,
        period_year,
        comparator,
    )


def stable_entity_key(
    *,
    subject_type: str,
    subject_name: str,
) -> str:
    return stable_uuid(
        "web_entity",
        subject_type,
        subject_name,
    )


def stable_canonical_fact_id(
    *,
    entity_key: str,
    parameter: str,
    value,
    value_text,
    unit,
    observed_date,
    period_year,
    comparator,
) -> str:
    return stable_uuid(
        "web_canonical_fact",
        entity_key,
        parameter,
        value,
        value_text,
        unit,
        observed_date,
        period_year,
        comparator,
    )
