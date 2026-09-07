from __future__ import annotations

import re

from src.extraction.evidence_models import (
    EvidenceUnit,
)


SUSPICIOUS = re.compile(
    r"""
    (
        \b[A-Za-z]{1,3}\d+[A-Za-z]?\b
        |
        \b\d+[A-Za-z]{1,3}\b
        |
        [A-Za-z]{2,}[^\x00-\x7F][A-Za-z]{2,}
    )
    """,
    re.VERBOSE,
)


class TextQualityAnalyzer:
    def analyze(
        self,
        units: list[
            EvidenceUnit
        ],
    ) -> dict:
        text_units = [
            unit
            for unit in units
            if unit.kind
            == "text_block"
            and (
                unit.text
                or ""
            ).strip()
        ]

        if not text_units:
            return {
                "text_units": 0,
                "corrupt_units": 0,
                "corrupt_ratio": 0.0,
                "ocr_recommended": False,
            }

        corrupt = 0

        for unit in text_units:
            text = (
                unit.text
                or ""
            )

            latin = sum(
                char.isascii()
                and char.isalpha()
                for char in text
            )

            cyrillic = sum(
                "\u0400"
                <= char
                <= "\u04FF"
                for char in text
            )

            suspicious_count = len(
                SUSPICIOUS.findall(
                    text
                )
            )

            likely_corrupt = (
                suspicious_count >= 2
                or (
                    latin >= 20
                    and cyrillic == 0
                    and len(
                        text
                    ) >= 40
                )
            )

            if likely_corrupt:
                corrupt += 1

        ratio = (
            corrupt
            / len(
                text_units
            )
        )

        return {
            "text_units":
            len(
                text_units
            ),

            "corrupt_units":
            corrupt,

            "corrupt_ratio":
            round(
                ratio,
                4,
            ),

            "ocr_recommended":
            (
                len(
                    text_units
                )
                >= 5
                and ratio
                >= 0.25
            ),
        }
