from __future__ import annotations

from src.web_pipeline.ids import (
    stable_canonical_fact_id,
    stable_entity_key,
)
from src.web_pipeline.models import (
    WebCanonicalFact,
    WebPipelineCandidate,
    WebValidationResult,
)


class WebCanonicalBuilder:
    def build(
        self,
        candidates: list[WebPipelineCandidate],
        validation: list[WebValidationResult],
    ) -> list[WebCanonicalFact]:
        decisions = {
            item.candidate_id: item
            for item in validation
        }

        output = []

        for candidate in candidates:
            result = decisions.get(
                candidate.candidate_id
            )

            if (
                result is None
                or result.decision != "VALIDATED"
            ):
                continue

            entity_key = stable_entity_key(
                subject_type=candidate.subject_type,
                subject_name=candidate.subject_name,
            )

            output.append(
                WebCanonicalFact(
                    canonical_fact_id=stable_canonical_fact_id(
                        entity_key=entity_key,
                        parameter=candidate.parameter,
                        value=candidate.value,
                        value_text=candidate.value_text,
                        unit=candidate.unit,
                        observed_date=candidate.observed_date,
                        period_year=candidate.period_year,
                        comparator=candidate.comparator,
                    ),
                    entity_key=entity_key,
                    source_name=candidate.source_name,
                    source_url=candidate.source_url,
                    subject_type=candidate.subject_type,
                    subject_name=candidate.subject_name,
                    parameter=candidate.parameter,
                    value=candidate.value,
                    value_text=candidate.value_text,
                    unit=candidate.unit,
                    observed_date=candidate.observed_date,
                    period_year=candidate.period_year,
                    comparator=candidate.comparator,
                    confidence=candidate.confidence,
                    evidence_text=candidate.evidence_text,
                    metadata={
                        **candidate.metadata,
                        "validation_decision": "VALIDATED",
                    },
                )
            )

        return output
