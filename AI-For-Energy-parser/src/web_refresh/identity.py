from __future__ import annotations

import hashlib
import json


def fact_identity_key(
    fact: dict,
) -> str:
    payload = {
        "global_entity_id":
        fact.get(
            "global_entity_id"
        ),

        "parameter":
        fact.get(
            "parameter"
        ),

        "observed_date":
        fact.get(
            "observed_date"
        ),

        "period_year":
        fact.get(
            "period_year"
        ),

        "temporal_precision":
        (
            fact.get(
                "metadata",
                {}
            )
            or {}
        ).get(
            "temporal_precision"
        ),
    }

    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )

    return hashlib.sha256(
        raw.encode(
            "utf-8"
        )
    ).hexdigest()


def fact_value_signature(
    fact: dict,
) -> str:
    payload = {
        "value":
        fact.get(
            "value"
        ),

        "value_text":
        fact.get(
            "value_text"
        ),

        "unit":
        fact.get(
            "unit"
        ),

        "comparator":
        fact.get(
            "comparator"
        ),
    }

    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )

    return hashlib.sha256(
        raw.encode(
            "utf-8"
        )
    ).hexdigest()
