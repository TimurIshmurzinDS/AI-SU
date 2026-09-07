from __future__ import annotations

import re

from src.web_semantics.base import BaseWebSemanticAdapter
from src.web_semantics.models import (
    WebSemanticEntity,
    WebSemanticFact,
    WebSemanticPreview,
)
from src.web_semantics.text import flat_text


class IHAOutlook2025SemanticAdapter(BaseWebSemanticAdapter):
    name = "iha-outlook-2025"
    priority = 100

    def supports(
        self,
        *,
        source_name: str,
        url: str,
    ) -> bool:
        return (
            source_name
            == "iha-outlook-2025"
            or (
                "hydropower.org"
                in url.casefold()
                and "2025-world-hydropower-outlook"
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
            "global_hydropower_sector"
        )

        subject_name = (
            "Global hydropower sector"
        )

        preview.entities.append(
            WebSemanticEntity(
                entity_type=subject_type,
                canonical_name=subject_name,
                confidence=0.99,
                source_text=(
                    "World Hydropower Outlook"
                ),
                metadata={
                    "publisher":
                    "International Hydropower Association",
                },
            )
        )

        additions_match = re.search(
            (
                r"global\s+hydropower\s+capacity"
                r".{0,60}?"
                r"(?P<total>\d+(?:\.\d+)?)\s*GW"
                r".{0,120}?"
                r"(?P<conventional>\d+(?:\.\d+)?)\s*GW"
                r".{0,80}?"
                r"(?P<pumped>\d+(?:\.\d+)?)\s*GW"
            ),
            flat,
            flags=re.I,
        )

        if additions_match:
            source_text = (
                additions_match.group(
                    0
                )
            )

            values = [
                (
                    "capacity_added_total",
                    "total",
                ),
                (
                    "capacity_added_conventional",
                    "conventional",
                ),
                (
                    "capacity_added_pumped_storage",
                    "pumped",
                ),
            ]

            for parameter, group in values:
                preview.facts.append(
                    WebSemanticFact(
                        subject_type=subject_type,
                        subject_name=subject_name,
                        parameter=parameter,
                        value=float(
                            additions_match.group(
                                group
                            )
                        ),
                        unit="GW",
                        period_year=2024,
                        confidence=0.99,
                        source_text=source_text,
                    )
                )

        pipeline_match = re.search(
            (
                r"pipeline"
                r".{0,80}?"
                r"(?:exceeds|over)"
                r"\s+"
                r"(?P<total>[\d,]+(?:\.\d+)?)\s*GW"
                r".{0,120}?"
                r"(?P<pumped>[\d,]+(?:\.\d+)?)\s*GW"
                r".{0,80}?"
                r"(?P<conventional>[\d,]+(?:\.\d+)?)\s*GW"
            ),
            flat,
            flags=re.I,
        )

        if pipeline_match:
            source_text = (
                pipeline_match.group(
                    0
                )
            )

            def number(
                group: str,
            ) -> float:
                return float(
                    pipeline_match.group(
                        group
                    ).replace(
                        ",",
                        "",
                    )
                )

            preview.facts.extend(
                [
                    WebSemanticFact(
                        subject_type=subject_type,
                        subject_name=subject_name,
                        parameter=(
                            "development_pipeline_total"
                        ),
                        value=number(
                            "total"
                        ),
                        unit="GW",
                        comparator="greater_than",
                        confidence=0.99,
                        source_text=source_text,
                    ),
                    WebSemanticFact(
                        subject_type=subject_type,
                        subject_name=subject_name,
                        parameter=(
                            "development_pipeline_pumped_storage"
                        ),
                        value=number(
                            "pumped"
                        ),
                        unit="GW",
                        confidence=0.99,
                        source_text=source_text,
                    ),
                    WebSemanticFact(
                        subject_type=subject_type,
                        subject_name=subject_name,
                        parameter=(
                            "development_pipeline_conventional"
                        ),
                        value=number(
                            "conventional"
                        ),
                        unit="GW",
                        confidence=0.99,
                        source_text=source_text,
                    ),
                ]
            )

        europe_match = re.search(
            (
                r"Europe"
                r".{0,80}?"
                r"(?P<generation>\d+(?:\.\d+)?)\s*TWh"
            ),
            flat,
            flags=re.I,
        )

        if europe_match:
            preview.facts.append(
                WebSemanticFact(
                    subject_type=(
                        "region"
                    ),
                    subject_name="Europe",
                    parameter=(
                        "hydropower_generation"
                    ),
                    value=float(
                        europe_match.group(
                            "generation"
                        )
                    ),
                    unit="TWh",
                    period_year=2024,
                    confidence=0.98,
                    source_text=(
                        europe_match.group(
                            0
                        )
                    ),
                )
            )

        if not preview.facts:
            preview.warnings.append(
                "No deterministic IHA Outlook facts were matched."
            )

        return preview
