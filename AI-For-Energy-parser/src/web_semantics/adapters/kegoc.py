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


class KEGOCSemanticAdapter(BaseWebSemanticAdapter):
    name = "kegoc"
    priority = 100

    def supports(
        self,
        *,
        source_name: str,
        url: str,
    ) -> bool:
        return (
            source_name == "kegoc"
            or "kegoc.kz" in url.casefold()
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
            "electricity_system"
        )

        subject_name = (
            "ЕЭС Республики Казахстан"
        )

        preview.entities.append(
            WebSemanticEntity(
                entity_type=subject_type,
                canonical_name=subject_name,
                aliases=[
                    "ЕЭС РК",
                    "Электроэнергетика Казахстана",
                ],
                region="Kazakhstan",
                confidence=0.99,
                source_text=(
                    "Электроэнергетика Республики Казахстан"
                ),
            )
        )

        station_match = re.search(
            (
                r"(?P<count>\d+)\s+"
                r"электрическ(?:их|ие)\s+"
                r"станц(?:ий|ии)"
            ),
            flat,
            flags=re.I,
        )

        date_match = re.search(
            (
                r"по\s+состоянию\s+на\s+"
                r"(?P<day>\d{2})\."
                r"(?P<month>\d{2})\."
                r"(?P<year>\d{4})"
            ),
            flat,
            flags=re.I,
        )

        observed_date = None

        if date_match:
            try:
                observed_date = date(
                    int(
                        date_match.group(
                            "year"
                        )
                    ),
                    int(
                        date_match.group(
                            "month"
                        )
                    ),
                    int(
                        date_match.group(
                            "day"
                        )
                    ),
                )
            except ValueError:
                observed_date = None

        if station_match:
            snippet = station_match.group(
                0
            )

            preview.facts.append(
                WebSemanticFact(
                    subject_type=subject_type,
                    subject_name=subject_name,
                    parameter=(
                        "power_station_count"
                    ),
                    value=int(
                        station_match.group(
                            "count"
                        )
                    ),
                    unit="count",
                    observed_date=(
                        observed_date
                    ),
                    confidence=0.99,
                    source_text=snippet,
                    metadata={
                        "scope":
                        "Kazakhstan",
                    },
                )
            )

        capacity_pattern = re.compile(
            (
                r"общая\s+установленная\s+мощность"
                r".{0,120}?"
                r"(?P<installed>\d[\d\s]*[,.]\d+)"
                r"\s*МВт"
                r".{0,120}?"
                r"располагаемая\s+мощность"
                r"\s*[—–-]?\s*"
                r"(?P<available>\d[\d\s]*[,.]\d+)"
                r"\s*МВт"
            ),
            flags=re.I,
        )

        capacity_match = (
            capacity_pattern.search(
                flat
            )
        )

        if capacity_match:
            installed_raw = (
                capacity_match.group(
                    "installed"
                )
            )

            available_raw = (
                capacity_match.group(
                    "available"
                )
            )

            def number(
                value: str,
            ) -> float:
                return float(
                    value.replace(
                        " ",
                        "",
                    ).replace(
                        ",",
                        ".",
                    )
                )

            preview.facts.extend(
                [
                    WebSemanticFact(
                        subject_type=subject_type,
                        subject_name=subject_name,
                        parameter=(
                            "installed_generation_capacity"
                        ),
                        value=number(
                            installed_raw
                        ),
                        unit="MW",
                        observed_date=(
                            observed_date
                        ),
                        confidence=0.99,
                        source_text=(
                            capacity_match.group(
                                0
                            )
                        ),
                        metadata={
                            "scope":
                            "Kazakhstan",
                        },
                    ),
                    WebSemanticFact(
                        subject_type=subject_type,
                        subject_name=subject_name,
                        parameter=(
                            "available_generation_capacity"
                        ),
                        value=number(
                            available_raw
                        ),
                        unit="MW",
                        observed_date=(
                            observed_date
                        ),
                        confidence=0.99,
                        source_text=(
                            capacity_match.group(
                                0
                            )
                        ),
                        metadata={
                            "scope":
                            "Kazakhstan",
                        },
                    ),
                ]
            )

        hpp_patterns = [
            (
                "Бухтарминский ГЭК",
                "hydropower_plant",
            ),
            (
                "Усть-Каменогорская ГЭС",
                "hydropower_plant",
            ),
            (
                "Шульбинская ГЭС",
                "hydropower_plant",
            ),
        ]

        for name, entity_type in hpp_patterns:
            match = re.search(
                re.escape(
                    name
                ),
                flat,
                flags=re.I,
            )

            if not match:
                continue

            canonical_name = (
                match.group(
                    0
                )
            )

            preview.entities.append(
                WebSemanticEntity(
                    entity_type=entity_type,
                    canonical_name=(
                        canonical_name
                    ),
                    region="Kazakhstan",
                    confidence=0.99,
                    source_text=(
                        canonical_name
                    ),
                    metadata={
                        "classification":
                        "national_significance_hydropower",
                    },
                )
            )

        if not preview.facts:
            preview.warnings.append(
                "No deterministic KEGOC system facts were matched."
            )

        return preview
