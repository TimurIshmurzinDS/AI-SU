from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from src.facts.models import CandidateFact
from src.ingestion.models import SourceAsset
from src.validation.models import (
    ValidatedFact,
    ValidationIssue,
)
from src.validation.rules import (
    BLOCKING_NUMERIC_FLAGS,
    ENTITY_REVIEW_FLAGS,
    NUMERIC_RULES,
    STALE_ENTITY_FLAGS_AFTER_REPAIR,
    normalize_unit,
    numeric_value,
)


MOJIBAKE = re.compile(
    r"(?:╨|╤|Ð|Ñ|�)"
)

WEIRD_ENTITY = re.compile(
    r"[<>\\^_=]{2,}|"
    r"\b[A-Za-z]{1,2}\d+[A-Za-z]*\b"
)


def _date_only(
    value: Any,
) -> date | None:
    if value is None:
        return None

    if isinstance(
        value,
        datetime,
    ):
        return value.date()

    if isinstance(
        value,
        date,
    ):
        return value

    if isinstance(
        value,
        str,
    ):
        try:
            return date.fromisoformat(
                value[:10]
            )
        except ValueError:
            return None

    return None


def _entity_quality(
    value: str | None,
) -> float:
    if not value:
        return 0.0

    text = " ".join(
        str(value).strip().split()
    )

    if len(text) < 2:
        return 0.0

    letters = sum(
        char.isalpha()
        for char
        in text
    )

    if letters < 2:
        return 0.1

    mojibake = len(
        MOJIBAKE.findall(
            text
        )
    )

    weird = len(
        WEIRD_ENTITY.findall(
            text
        )
    )

    punctuation = sum(
        not (
            char.isalnum()
            or char.isspace()
            or char
            in ".-–—()/*'’"
        )
        for char
        in text
    )

    score = 1.0

    score -= min(
        0.55,
        mojibake * 0.25,
    )

    score -= min(
        0.45,
        weird * 0.12,
    )

    score -= min(
        0.25,
        punctuation
        / max(1, len(text)),
    )

    return max(
        0.0,
        min(
            1.0,
            score,
        ),
    )


def _issue(
    code: str,
    severity: str,
    message: str,
    *,
    field: str | None = None,
    metadata: dict | None = None,
):
    return ValidationIssue(
        code=code,
        severity=severity,
        message=message,
        field=field,
        metadata=metadata or {},
    )


class ValidationEngine:
    """
    Conservative CandidateFact validator.

    Validation answers whether a candidate is safe enough for canonical DWH
    loading. It does not mutate the original CandidateFact.
    """

    def validate(
        self,
        candidate: CandidateFact,
        *,
        asset: SourceAsset | None = None,
    ) -> ValidatedFact:
        issues: list[
            ValidationIssue
        ] = []

        checks: dict[
            str,
            Any,
        ] = {}

        normalized_unit = (
            normalize_unit(
                candidate.unit
            )
        )

        normalized_value = (
            candidate.value
        )

        # ------------------------------------------------------------
        # 1. Layer / domain routing.
        # ------------------------------------------------------------
        if (
            candidate.domain
            == "source_metadata"
        ):
            issues.append(
                _issue(
                    "SOURCE_METADATA_NOT_CANONICAL_FACT",
                    "warning",
                    (
                        "Source/document metadata belongs to a source "
                        "dimension, not directly to canonical fact tables."
                    ),
                    field="domain",
                )
            )

        if (
            candidate.domain
            == "generic_table"
        ):
            issues.append(
                _issue(
                    "GENERIC_SCHEMA_NOT_MAPPED",
                    "warning",
                    (
                        "Generic table fact has not yet been mapped to a "
                        "canonical domain schema."
                    ),
                    field="domain",
                )
            )

        if (
            candidate.parameter
            == "unclassified_numeric_mention"
        ):
            issues.append(
                _issue(
                    "UNCLASSIFIED_PARAMETER",
                    "warning",
                    (
                        "Numeric mention has no canonical parameter mapping."
                    ),
                    field="parameter",
                )
            )

        # ------------------------------------------------------------
        # 2. Numeric parameter / unit / range checks.
        # ------------------------------------------------------------
        rule = (
            NUMERIC_RULES.get(
                candidate.parameter
            )
        )

        if rule is not None:
            number = (
                numeric_value(
                    candidate.value
                )
            )

            checks[
                "numeric_parameter"
            ] = True

            if number is None:
                issues.append(
                    _issue(
                        "INVALID_NUMERIC_TYPE",
                        "error",
                        (
                            f"{candidate.parameter} must be numeric, got "
                            f"{type(candidate.value).__name__}."
                        ),
                        field="value",
                    )
                )
            else:
                normalized_value = (
                    int(number)
                    if number.is_integer()
                    else number
                )

                if (
                    normalized_unit
                    not in rule
                    .expected_units
                ):
                    issues.append(
                        _issue(
                            "UNIT_MISMATCH",
                            "error",
                            (
                                f"{candidate.parameter} expects "
                                f"{rule.expected_units}, got "
                                f"{normalized_unit!r}."
                            ),
                            field="unit",
                            metadata={
                                "expected":
                                list(
                                    rule
                                    .expected_units
                                ),

                                "actual":
                                normalized_unit,
                            },
                        )
                    )

                if (
                    rule.minimum
                    is not None
                    and number
                    < rule.minimum
                ):
                    severity = (
                        "error"
                        if (
                            rule
                            .negative_is_error
                            and number < 0
                        )
                        else "warning"
                    )

                    issues.append(
                        _issue(
                            "VALUE_BELOW_PLAUSIBLE_RANGE",
                            severity,
                            (
                                f"{candidate.parameter}={number} is below "
                                f"the conservative validation floor "
                                f"{rule.minimum}."
                            ),
                            field="value",
                        )
                    )

                if (
                    rule.maximum
                    is not None
                    and number
                    > rule.maximum
                ):
                    issues.append(
                        _issue(
                            "VALUE_ABOVE_PLAUSIBLE_RANGE",
                            "warning",
                            (
                                f"{candidate.parameter}={number} is above "
                                f"the conservative validation ceiling "
                                f"{rule.maximum}."
                            ),
                            field="value",
                        )
                    )

        # ------------------------------------------------------------
        # 3. Provenance / evidence.
        # ------------------------------------------------------------
        evidence_count = len(
            candidate.evidence
        )

        checks[
            "evidence_count"
        ] = evidence_count

        if evidence_count == 0:
            issues.append(
                _issue(
                    "NO_PROVENANCE",
                    "error",
                    (
                        "Candidate has no evidence reference and must not "
                        "enter the canonical DWH."
                    ),
                    field="evidence",
                )
            )

        elif evidence_count >= 2:
            checks[
                "multi_evidence_support"
            ] = True

        # ------------------------------------------------------------
        # 4. Entity quality.
        # ------------------------------------------------------------
        entity_required = (
            candidate.domain
            in {
                "hydrology",
                "reservoir",
            }
        )

        entity_quality = (
            _entity_quality(
                candidate.entity_raw
            )
        )

        checks[
            "entity_quality"
        ] = round(
            entity_quality,
            4,
        )

        repaired = (
            "ENTITY_REPAIRED_FROM_OCR"
            in candidate.quality_flags
        )

        if entity_required:
            if not candidate.entity_raw:
                issues.append(
                    _issue(
                        "MISSING_ENTITY",
                        "warning",
                        (
                            "Canonical hydrology/reservoir facts require an "
                            "entity."
                        ),
                        field="entity_raw",
                    )
                )

            elif (
                entity_quality < 0.60
            ):
                issues.append(
                    _issue(
                        "LOW_ENTITY_QUALITY",
                        "warning",
                        (
                            "Current entity label is not reliable enough for "
                            "automatic canonical entity creation."
                        ),
                        field="entity_raw",
                        metadata={
                            "entity_quality":
                            entity_quality,
                        },
                    )
                )

        current_flags = set(
            candidate.quality_flags
        )

        if repaired:
            # These flags describe the pre-repair text and must not poison the
            # new OCR-repaired entity. Preserve them in provenance/metadata,
            # but do not use them as current-entity blockers.
            current_entity_flags = (
                current_flags
                - STALE_ENTITY_FLAGS_AFTER_REPAIR
            )
        else:
            current_entity_flags = (
                current_flags
            )

        if (
            current_entity_flags
            & ENTITY_REVIEW_FLAGS
        ):
            issues.append(
                _issue(
                    "ENTITY_REQUIRES_REVIEW",
                    "warning",
                    (
                        "Entity repair/resolution layer marked this entity as "
                        "ambiguous or requiring review."
                    ),
                    field="entity_raw",
                    metadata={
                        "flags":
                        sorted(
                            current_entity_flags
                            & ENTITY_REVIEW_FLAGS
                        )
                    },
                )
            )

        # ------------------------------------------------------------
        # 5. Extraction quality flags.
        # ------------------------------------------------------------
        numeric_blockers = (
            current_flags
            & BLOCKING_NUMERIC_FLAGS
        )

        if numeric_blockers:
            issues.append(
                _issue(
                    "NUMERIC_EVIDENCE_UNCERTAIN",
                    "warning",
                    (
                        "Extraction layer marked the numeric value as "
                        "uncertain."
                    ),
                    field="value",
                    metadata={
                        "flags":
                        sorted(
                            numeric_blockers
                        )
                    },
                )
            )

        # Generic corrupt-text flags are review-worthy only when the current
        # entity was not successfully repaired and they still describe the
        # active candidate.
        if (
            not repaired
            and "CORRUPT_TEXT_ENCODING"
            in current_flags
        ):
            issues.append(
                _issue(
                    "CORRUPT_SOURCE_TEXT",
                    "warning",
                    (
                        "Candidate originates from text with known encoding/"
                        "glyph corruption."
                    ),
                )
            )

        # ------------------------------------------------------------
        # 6. Temporal checks.
        # ------------------------------------------------------------
        observation_date = (
            _date_only(
                candidate
                .observation_date
            )
        )

        publication_date = (
            _date_only(
                getattr(
                    asset,
                    "publication_date",
                    None,
                )
                if asset
                else None
            )
        )

        checks[
            "observation_date"
        ] = (
            observation_date
            .isoformat()
            if observation_date
            else None
        )

        checks[
            "publication_date"
        ] = (
            publication_date
            .isoformat()
            if publication_date
            else None
        )

        if (
            candidate.domain
            in {
                "hydrology",
                "reservoir",
            }
            and observation_date
            is None
        ):
            issues.append(
                _issue(
                    "MISSING_OBSERVATION_DATE",
                    "warning",
                    (
                        "Observation fact has no observation date."
                    ),
                    field="observation_date",
                )
            )

        if (
            observation_date
            and publication_date
            and observation_date
            > (
                publication_date
                + timedelta(days=1)
            )
        ):
            issues.append(
                _issue(
                    "OBSERVATION_AFTER_PUBLICATION",
                    "warning",
                    (
                        "Observation date is later than the source publication "
                        "date by more than one day."
                    ),
                    field="observation_date",
                )
            )

        # ------------------------------------------------------------
        # 7. Confidence.
        # ------------------------------------------------------------
        confidence = float(
            candidate.confidence
        )

        checks[
            "candidate_confidence"
        ] = confidence

        if confidence < 0.50:
            issues.append(
                _issue(
                    "LOW_EXTRACTION_CONFIDENCE",
                    "warning",
                    (
                        f"Candidate extraction confidence is only "
                        f"{confidence:.3f}."
                    ),
                    field="confidence",
                )
            )

        # ------------------------------------------------------------
        # 8. Final decision.
        # ------------------------------------------------------------
        has_error = any(
            issue.severity
            == "error"
            for issue
            in issues
        )

        has_warning = any(
            issue.severity
            == "warning"
            for issue
            in issues
        )

        if has_error:
            decision = (
                "REJECTED"
            )

        elif has_warning:
            decision = (
                "REVIEW"
            )

        else:
            decision = (
                "VALIDATED"
            )

        penalty = sum(
            (
                0.65
                if issue.severity
                == "error"
                else 0.18
                if issue.severity
                == "warning"
                else 0.0
            )
            for issue
            in issues
        )

        evidence_bonus = (
            0.03
            if evidence_count
            >= 2
            else 0.0
        )

        score = (
            0.58
            * confidence
            + 0.42
            * max(
                0.0,
                1.0
                - penalty,
            )
            + evidence_bonus
        )

        score = max(
            0.0,
            min(
                1.0,
                score,
            ),
        )

        return ValidatedFact(
            candidate=candidate,
            decision=decision,
            validation_score=round(
                score,
                4,
            ),
            normalized_value=(
                normalized_value
            ),
            normalized_unit=(
                normalized_unit
            ),
            issues=issues,
            checks=checks,
            metadata={
                "entity_repaired":
                repaired,

                "original_quality_flags":
                list(
                    candidate
                    .quality_flags
                ),
            },
        )
