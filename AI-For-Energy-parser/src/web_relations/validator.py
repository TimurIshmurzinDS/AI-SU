from __future__ import annotations

from src.web_relations.models import (
    RelationCandidate,
)


ALLOWED_PREDICATES = {
    "DESCRIBES",
    "HAS_REGIONAL_METRIC",
}


class WebRelationValidator:
    def validate(
        self,
        candidate: RelationCandidate,
    ) -> RelationCandidate:
        reasons = []

        if (
            candidate.subject_entity_id
            == candidate.object_entity_id
        ):
            candidate.status = "REJECTED"

            reasons.append(
                "SELF_RELATION_NOT_ALLOWED"
            )

        if (
            candidate.predicate
            not in ALLOWED_PREDICATES
        ):
            candidate.status = "REJECTED"

            reasons.append(
                "PREDICATE_NOT_ALLOWED"
            )

        if (
            not candidate.evidence.source_url
        ):
            reasons.append(
                "MISSING_SOURCE_URL"
            )

        evidence_text = (
            candidate.evidence
            .evidence_text
            .strip()
        )

        if not evidence_text:
            reasons.append(
                "MISSING_EVIDENCE_TEXT"
            )

        required_terms = (
            candidate.metadata.get(
                "required_evidence_terms",
                []
            )
        )

        missing_terms = []

        normalized_evidence = (
            evidence_text.casefold()
        )

        for term in required_terms:
            if (
                str(
                    term
                ).casefold()
                not in normalized_evidence
            ):
                missing_terms.append(
                    str(
                        term
                    )
                )

        if missing_terms:
            reasons.append(
                "MISSING_REQUIRED_EVIDENCE_TERMS:"
                + ",".join(
                    missing_terms
                )
            )

        if (
            candidate.status
            == "REJECTED"
        ):
            candidate.validation_reasons = (
                reasons
            )

            return candidate

        if reasons:
            candidate.status = "REVIEW"
        else:
            candidate.status = "VALIDATED"

        candidate.validation_reasons = (
            reasons
        )

        return candidate
