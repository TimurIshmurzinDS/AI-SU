from __future__ import annotations

from collections import OrderedDict

from src.facts.models import (
    CandidateFact,
)


def _rounded_value(value):
    if isinstance(
        value,
        float,
    ):
        return round(
            value,
            8,
        )

    return value


def fact_key(
    fact: CandidateFact,
):
    return (
        fact.domain,
        fact.entity_key,
        fact.entity_raw,
        fact.parameter,
        _rounded_value(
            fact.value
        ),
        fact.unit,
        fact.observation_date,
        fact.region,
    )


class FactDeduplicator:
    def merge(
        self,
        facts: list[
            CandidateFact
        ],
    ) -> list[
        CandidateFact
    ]:
        merged = OrderedDict()

        for fact in facts:
            key = fact_key(
                fact
            )

            existing = merged.get(
                key
            )

            if existing is None:
                merged[key] = fact
                continue

            seen_evidence = {
                item.evidence_id
                for item
                in existing.evidence
            }

            for evidence in fact.evidence:
                if (
                    evidence.evidence_id
                    not in seen_evidence
                ):
                    existing.evidence.append(
                        evidence
                    )

                    seen_evidence.add(
                        evidence.evidence_id
                    )

            existing.confidence = max(
                existing.confidence,
                fact.confidence,
            )

            existing.quality_flags = sorted(
                set(
                    existing.quality_flags
                    + fact.quality_flags
                )
            )

            existing.metadata[
                "merged_candidate_count"
            ] = (
                int(
                    existing.metadata.get(
                        "merged_candidate_count",
                        1,
                    )
                )
                + 1
            )

        return list(
            merged.values()
        )
