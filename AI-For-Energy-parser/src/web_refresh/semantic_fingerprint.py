from __future__ import annotations

import hashlib
import json

from src.web_refresh.identity import fact_identity_key, fact_value_signature


def semantic_fingerprint(facts: list[dict]) -> str:
    normalized = []
    for fact in facts:
        normalized.append({
            "identity_key": fact_identity_key(fact),
            "value_signature": fact_value_signature(fact),
            "source_name": fact.get("source_name"),
        })
    normalized.sort(
        key=lambda item: (
            item.get("source_name") or "",
            item["identity_key"],
            item["value_signature"],
        )
    )
    payload = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def semantic_fingerprint_by_source(
    facts: list[dict],
) -> dict[str, str]:
    grouped = {}
    for fact in facts:
        grouped.setdefault(
            fact["source_name"],
            [],
        ).append(fact)
    return {
        source_name: semantic_fingerprint(source_facts)
        for source_name, source_facts in grouped.items()
    }
