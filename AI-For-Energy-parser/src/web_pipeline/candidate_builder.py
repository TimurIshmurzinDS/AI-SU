from __future__ import annotations

from src.web_pipeline.ids import stable_candidate_id
from src.web_pipeline.models import WebPipelineCandidate
from src.web_semantics.models import WebSemanticPreview


class WebCandidateBuilder:
    def build(
        self,
        preview: WebSemanticPreview,
    ) -> list[WebPipelineCandidate]:
        candidates = []

        for fact in preview.facts:
            candidates.append(
                WebPipelineCandidate(
                    candidate_id=stable_candidate_id(
                        source_name=preview.source_name,
                        source_url=preview.source_url,
                        subject_type=fact.subject_type,
                        subject_name=fact.subject_name,
                        parameter=fact.parameter,
                        value=fact.value,
                        value_text=fact.value_text,
                        unit=fact.unit,
                        observed_date=fact.observed_date,
                        period_year=fact.period_year,
                        comparator=fact.comparator,
                    ),
                    source_name=preview.source_name,
                    source_url=preview.source_url,
                    subject_type=fact.subject_type,
                    subject_name=fact.subject_name,
                    parameter=fact.parameter,
                    value=fact.value,
                    value_text=fact.value_text,
                    unit=fact.unit,
                    observed_date=fact.observed_date,
                    period_year=fact.period_year,
                    comparator=fact.comparator,
                    confidence=fact.confidence,
                    evidence_text=fact.source_text,
                    metadata={
                        **fact.metadata,
                        "semantic_source": "web_adapter",
                    },
                )
            )

        return candidates
