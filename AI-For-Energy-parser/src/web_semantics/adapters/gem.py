from __future__ import annotations

import re
from datetime import date

from src.web_semantics.base import BaseWebSemanticAdapter
from src.web_semantics.models import (
    WebSemanticEntity,
    WebSemanticFact,
    WebSemanticPreview,
)
from src.web_semantics.text import flat_text


MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


class GEMHydropowerSemanticAdapter(BaseWebSemanticAdapter):
    name = "gem-hydropower"
    priority = 100

    def supports(
        self,
        *,
        source_name: str,
        url: str,
    ) -> bool:
        return (
            source_name
            == "gem-hydropower"
            or (
                "globalenergymonitor.org"
                in url.casefold()
                and "global-hydropower-tracker"
                in url.casefold()
            )
        )

    def extract(
        self,
        *,
        source_name: str,
        url: str,
        title: str | None,
        text: str,
    ) -> WebSemanticPreview:
        preview = WebSemanticPreview(
            source_name=source_name,
            source_url=url,
            title=title,
        )

        flat = flat_text(
            text
        )

        subject_type = (
            "dataset"
        )

        subject_name = (
            "Global Hydropower Tracker"
        )

        preview.entities.append(
            WebSemanticEntity(
                entity_type=subject_type,
                canonical_name=subject_name,
                confidence=0.99,
                source_text=(
                    "Global Hydropower Tracker"
                ),
                metadata={
                    "publisher":
                    "Global Energy Monitor",
                },
            )
        )

        release_match = re.search(
            (
                r"most\s+recent\s+release"
                r".{0,80}?"
                r"(?:was\s+in\s+)?"
                r"(?P<month>"
                + "|".join(
                    MONTHS
                )
                + r")"
                r"\s+"
                r"(?P<year>20\d{2})"
            ),
            flat,
            flags=re.I,
        )

        if release_match:
            month_name = (
                release_match.group(
                    "month"
                )
                .casefold()
            )

            year = int(
                release_match.group(
                    "year"
                )
            )

            month = (
                MONTHS[
                    month_name
                ]
            )

            preview.facts.append(
                WebSemanticFact(
                    subject_type=subject_type,
                    subject_name=subject_name,
                    parameter=(
                        "dataset_release_date"
                    ),
                    value_text=(
                        f"{year:04d}-"
                        f"{month:02d}"
                    ),
                    observed_date=date(
                        year,
                        month,
                        1,
                    ),
                    comparator=(
                        "month_precision"
                    ),
                    confidence=0.99,
                    source_text=(
                        release_match.group(
                            0
                        )
                    ),
                    metadata={
                        "date_precision":
                        "month",
                    },
                )
            )

        pumped_match = re.search(
            (
                r"pumped\s+storage\s+hydropower"
                r".{0,120}?"
                r"(?:nearly|approximately|about)"
                r"\s+"
                r"(?P<percent>\d+(?:\.\d+)?)\s*%"
                r".{0,100}?"
                r"under\s+construction"
            ),
            flat,
            flags=re.I,
        )

        if pumped_match:
            preview.facts.append(
                WebSemanticFact(
                    subject_type=(
                        "global_hydropower_sector"
                    ),
                    subject_name=(
                        "Global hydropower sector"
                    ),
                    parameter=(
                        "pumped_storage_share_of_capacity_under_construction"
                    ),
                    value=float(
                        pumped_match.group(
                            "percent"
                        )
                    ),
                    unit="percent",
                    comparator="approximately",
                    confidence=0.97,
                    source_text=(
                        pumped_match.group(
                            0
                        )
                    ),
                )
            )

        if not preview.facts:
            preview.warnings.append(
                "No deterministic GEM hydropower facts were matched."
            )

        return preview
