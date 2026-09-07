from __future__ import annotations

import re
from typing import Any

from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)


IDENTIFIER_HINTS = (
    "name",
    "назван",
    "атау",
    "river",
    "река",
    "өзен",
    "station",
    "пост",
    "бекет",
    "reservoir",
    "водохрани",
    "қойма",
    "plant",
    "project",
    "hpp",
    "гэс",
    "id",
    "code",
)


def _normalized_parameter(
    value: str,
) -> str:
    text = (
        str(value)
        .strip()
        .casefold()
    )

    text = re.sub(
        r"\s+",
        "_",
        text,
    )

    text = re.sub(
        r"[^\wа-яёәіңғүұқөһ]+",
        "_",
        text,
        flags=re.I,
    )

    text = re.sub(
        r"_+",
        "_",
        text,
    ).strip("_")

    return (
        text
        or "unnamed_column"
    )


def _is_scalar(
    value: Any,
) -> bool:
    return (
        value is None
        or isinstance(
            value,
            (
                str,
                int,
                float,
                bool,
            ),
        )
    )


def _entity_from_values(
    values: dict,
) -> tuple[
    str | None,
    str | None,
]:
    # First prefer semantically likely identifier columns.
    for column, value in values.items():
        if (
            value is None
            or not isinstance(
                value,
                str,
            )
            or not value.strip()
        ):
            continue

        lowered = (
            str(column)
            .casefold()
        )

        if any(
            hint in lowered
            for hint
            in IDENTIFIER_HINTS
        ):
            return (
                value.strip(),
                str(column),
            )

    # Then use first non-empty textual field.
    for column, value in values.items():
        if (
            isinstance(
                value,
                str,
            )
            and value.strip()
        ):
            return (
                value.strip(),
                str(column),
            )

    return (
        None,
        None,
    )


def _entity_key(
    value: str | None,
) -> str | None:
    if not value:
        return None

    return " ".join(
        value
        .casefold()
        .split()
    )


class GenericTableFactExtractor:
    """
    Source-agnostic fallback for CSV/XLSX/HTML/PDF table rows.

    It never pretends to know domain semantics. Source columns are preserved as
    candidate parameters so useful values are not lost before a dedicated
    mapping/adaptor exists.
    """

    def extract(
        self,
        unit: EvidenceUnit,
        *,
        observation_date=None,
        region=None,
    ) -> list[CandidateFact]:
        if unit.kind != "table_row":
            return []

        content = (
            unit.content
            if isinstance(
                unit.content,
                dict,
            )
            else {}
        )

        values = (
            content.get(
                "values"
            )
            or {}
        )

        if not isinstance(
            values,
            dict,
        ):
            return []

        entity_raw, entity_column = (
            _entity_from_values(
                values
            )
        )

        facts = []

        for column, value in values.items():
            if value is None:
                continue

            if (
                isinstance(
                    value,
                    str,
                )
                and not value.strip()
            ):
                continue

            if not _is_scalar(
                value
            ):
                value = str(
                    value
                )

            parameter = (
                _normalized_parameter(
                    str(column)
                )
            )

            facts.append(
                CandidateFact(
                    asset_id=(
                        unit.asset_id
                    ),
                    domain=(
                        "generic_table"
                    ),
                    entity_type=(
                        "table_row"
                    ),
                    entity_raw=(
                        entity_raw
                    ),
                    entity_key=(
                        _entity_key(
                            entity_raw
                        )
                    ),
                    parameter=parameter,
                    value=value,
                    value_text=str(
                        value
                    ),
                    observation_date=(
                        observation_date
                    ),
                    region=region,
                    confidence=0.80,
                    extraction_method=(
                        "generic_table_field"
                    ),
                    evidence=[
                        FactEvidenceRef(
                            evidence_id=(
                                unit
                                .evidence_id
                            ),
                            kind=unit.kind,
                            locator=(
                                unit.locator
                            ),
                        )
                    ],
                    metadata={
                        "source_column":
                        str(column),

                        "entity_column":
                        entity_column,

                        "table_id":
                        content.get(
                            "table_id"
                        ),

                        "table_name":
                        content.get(
                            "table_name"
                        ),
                    },
                )
            )

        return facts
