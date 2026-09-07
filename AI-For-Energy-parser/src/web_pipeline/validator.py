from __future__ import annotations

from src.web_pipeline.models import (
    WebPipelineCandidate,
    WebValidationResult,
)


KNOWN_UNITS = {
    "MW",
    "GW",
    "TWh",
    "percent",
    "count",
}


class WebCandidateValidator:
    def validate(
        self,
        candidate: WebPipelineCandidate,
    ) -> WebValidationResult:
        if not (
            candidate.subject_type
            and candidate.subject_name
            and candidate.parameter
        ):
            return WebValidationResult(
                candidate_id=candidate.candidate_id,
                decision="REJECTED",
                reasons=["MISSING_SUBJECT_OR_PARAMETER"],
            )

        if (
            candidate.value is None
            and not candidate.value_text
        ):
            return WebValidationResult(
                candidate_id=candidate.candidate_id,
                decision="REJECTED",
                reasons=["MISSING_VALUE"],
            )

        reasons = []

        if (
            candidate.value is not None
            and candidate.unit
            and candidate.unit not in KNOWN_UNITS
        ):
            reasons.append(
                "UNIT_REQUIRES_REVIEW"
            )

        if candidate.confidence < 0.95:
            reasons.append(
                "LOW_CONFIDENCE"
            )

        if not (
            candidate.evidence_text
            and candidate.evidence_text.strip()
        ):
            reasons.append(
                "MISSING_EVIDENCE_TEXT"
            )

        if reasons:
            return WebValidationResult(
                candidate_id=candidate.candidate_id,
                decision="REVIEW",
                reasons=reasons,
            )

        return WebValidationResult(
            candidate_id=candidate.candidate_id,
            decision="VALIDATED",
            reasons=[],
        )

    def validate_many(
        self,
        candidates: list[WebPipelineCandidate],
    ) -> list[WebValidationResult]:
        return [
            self.validate(candidate)
            for candidate in candidates
        ]
