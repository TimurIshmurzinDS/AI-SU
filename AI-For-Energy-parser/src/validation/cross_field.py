from __future__ import annotations

from collections import defaultdict

from src.validation.models import (
    ValidatedFact,
    ValidationIssue,
)
from src.validation.rules import (
    numeric_value,
)


def _group_key(
    item: ValidatedFact,
):
    fact = item.candidate

    return (
        fact.domain,
        fact.entity_key
        or fact.entity_raw,
        fact.observation_date,
        fact.region,
    )


def _warning(
    code: str,
    message: str,
    *,
    metadata=None,
):
    return ValidationIssue(
        code=code,
        severity="warning",
        message=message,
        metadata=metadata or {},
    )


class CrossFieldValidator:
    """
    Conservative checks that require several facts from the same
    entity/date/region group.
    """

    def apply(
        self,
        items: list[
            ValidatedFact
        ],
    ) -> list[
        ValidatedFact
    ]:
        groups = defaultdict(
            list
        )

        for item in items:
            groups[
                _group_key(
                    item
                )
            ].append(
                item
            )

        for group in (
            groups.values()
        ):
            by_parameter = {
                item.candidate.parameter:
                item
                for item
                in group
            }

            self._reservoir_checks(
                by_parameter
            )

        return items

    def _downgrade_to_review(
        self,
        item: ValidatedFact,
        issue: ValidationIssue,
    ):
        item.issues.append(
            issue
        )

        if (
            item.decision
            == "VALIDATED"
        ):
            item.decision = (
                "REVIEW"
            )

        item.validation_score = max(
            0.0,
            round(
                item.validation_score
                - 0.12,
                4,
            ),
        )

    def _reservoir_checks(
        self,
        by_parameter,
    ):
        normal_volume = (
            by_parameter.get(
                "normal_volume"
            )
        )

        actual_volume = (
            by_parameter.get(
                "actual_volume"
            )
        )

        if (
            normal_volume
            and actual_volume
        ):
            normal = (
                numeric_value(
                    normal_volume
                    .normalized_value
                )
            )

            actual = (
                numeric_value(
                    actual_volume
                    .normalized_value
                )
            )

            if (
                normal is not None
                and actual is not None
                and normal > 0
                and actual
                > normal * 1.5
            ):
                self._downgrade_to_review(
                    actual_volume,
                    _warning(
                        "ACTUAL_VOLUME_FAR_ABOVE_NORMAL",
                        (
                            "Actual reservoir volume is more than 150% of "
                            "normal volume; verify column mapping/unit."
                        ),
                        metadata={
                            "normal_volume":
                            normal,

                            "actual_volume":
                            actual,
                        },
                    ),
                )

        normal_level = (
            by_parameter.get(
                "normal_level"
            )
        )

        actual_level = (
            by_parameter.get(
                "actual_level"
            )
        )

        if (
            normal_level
            and actual_level
        ):
            normal = (
                numeric_value(
                    normal_level
                    .normalized_value
                )
            )

            actual = (
                numeric_value(
                    actual_level
                    .normalized_value
                )
            )

            if (
                normal is not None
                and actual is not None
                and (
                    actual
                    - normal
                )
                > 50
            ):
                self._downgrade_to_review(
                    actual_level,
                    _warning(
                        "ACTUAL_LEVEL_FAR_ABOVE_NORMAL",
                        (
                            "Actual reservoir level exceeds normal level by "
                            "more than 50 m; verify extraction."
                        ),
                        metadata={
                            "normal_level":
                            normal,

                            "actual_level":
                            actual,
                        },
                    ),
                )
