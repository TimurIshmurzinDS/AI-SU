from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from src.facts.models import CandidateFact


TEXT_METHODS = {
    "text_regex",
    "ocr_text_regex",
    "reconstructed_text_regex",
}

STRUCTURED_METHODS = {
    "kazhydromet_table_evidence",
    "generic_table_field",
    "record_field",
    "spatial_property",
}


def _normalized_value(value):
    if isinstance(
        value,
        float,
    ):
        return round(
            value,
            8,
        )

    if isinstance(
        value,
        str,
    ):
        return " ".join(
            value
            .casefold()
            .split()
        )

    return value


def _signature(
    fact: CandidateFact,
):
    return (
        fact.parameter,
        _normalized_value(
            fact.value
        ),
        fact.unit,
        fact.observation_date,
        fact.region,
    )


def _append_unique_evidence(
    target: CandidateFact,
    source: CandidateFact,
):
    seen = {
        item.evidence_id
        for item
        in target.evidence
    }

    for evidence in (
        source.evidence
    ):
        if (
            evidence.evidence_id
            in seen
        ):
            continue

        target.evidence.append(
            evidence
        )

        seen.add(
            evidence.evidence_id
        )


class FactCorroborator:
    """
    Merge exact text/OCR confirmations into a unique structured candidate.

    Safety rule:
    - exact parameter/value/unit/date/region match;
    - there must be exactly ONE structured fact with that signature.

    If several stations share the same value, no automatic attribution occurs.
    """

    def corroborate(
        self,
        facts: list[CandidateFact],
    ) -> tuple[
        list[CandidateFact],
        dict,
    ]:
        facts = [
            deepcopy(
                fact
            )
            for fact
            in facts
        ]

        structured = (
            defaultdict(list)
        )

        for index, fact in enumerate(
            facts
        ):
            if (
                fact.extraction_method
                in STRUCTURED_METHODS
            ):
                structured[
                    _signature(
                        fact
                    )
                ].append(
                    index
                )

        consumed = set()
        corroborated = 0
        ambiguous = 0

        for index, fact in enumerate(
            facts
        ):
            if (
                fact.extraction_method
                not in TEXT_METHODS
            ):
                continue

            if (
                fact.parameter
                == "unclassified_numeric_mention"
            ):
                continue

            matches = (
                structured.get(
                    _signature(
                        fact
                    ),
                    [],
                )
            )

            if len(matches) == 1:
                target = (
                    facts[
                        matches[0]
                    ]
                )

                _append_unique_evidence(
                    target,
                    fact,
                )

                target.confidence = min(
                    0.995,
                    max(
                        target.confidence,
                        fact.confidence,
                    )
                    + 0.025,
                )

                target.quality_flags = sorted(
                    set(
                        target.quality_flags
                        + [
                            (
                                "CORROBORATED_BY_"
                                "OCR_TEXT"
                                if fact
                                .extraction_method
                                in {
                                    "ocr_text_regex",
                                    "reconstructed_text_regex",
                                }
                                else (
                                    "CORROBORATED_BY_TEXT"
                                )
                            )
                        ]
                    )
                )

                target.metadata[
                    "corroborated_evidence_count"
                ] = (
                    int(
                        target.metadata.get(
                            "corroborated_evidence_count",
                            0,
                        )
                    )
                    + len(
                        fact.evidence
                    )
                )

                consumed.add(
                    index
                )

                corroborated += 1

            elif len(matches) > 1:
                ambiguous += 1

                fact.quality_flags = sorted(
                    set(
                        fact.quality_flags
                        + [
                            "AMBIGUOUS_CORROBORATION_TARGET"
                        ]
                    )
                )

        result = [
            fact
            for index, fact
            in enumerate(
                facts
            )
            if index
            not in consumed
        ]

        return (
            result,
            {
                "corroborated_text_facts":
                corroborated,

                "ambiguous_text_facts":
                ambiguous,

                "facts_before":
                len(facts),

                "facts_after":
                len(result),
            },
        )
