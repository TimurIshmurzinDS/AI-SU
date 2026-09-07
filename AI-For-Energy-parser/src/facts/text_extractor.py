from __future__ import annotations

import re
from datetime import date

from src.extraction.evidence_models import EvidenceUnit
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)


NUMBER = r"[-+]?\d+(?:[.,]\d+)?"

DATE_RE = re.compile(
    r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](20\d{2})(?!\d)"
)

UNIT_PATTERNS = [
    (
        re.compile(
            rf"(?P<value>{NUMBER})\s*"
            rf"(?:м³/с|м3/с|м\^3/с|м³/сек|м3/сек|m3/s|m³/s)",
            re.I,
        ),
        "m3/s",
    ),
    (
        re.compile(
            rf"(?P<value>{NUMBER})\s*"
            rf"(?:млн\.?\s*м³|млн\.?\s*м3|million\s*m3)",
            re.I,
        ),
        "million_m3",
    ),
    (
        re.compile(
            rf"(?P<value>{NUMBER})\s*(?:мвт|mw)",
            re.I,
        ),
        "MW",
    ),
    (
        re.compile(
            rf"(?P<value>{NUMBER})\s*%",
            re.I,
        ),
        "%",
    ),
    (
        re.compile(
            rf"(?P<value>{NUMBER})\s*(?:см|cm)\b",
            re.I,
        ),
        "cm",
    ),
    (
        re.compile(
            rf"(?P<value>{NUMBER})\s*(?:м|m)\b",
            re.I,
        ),
        "m",
    ),
]


PARAMETER_HINTS = [
    (
        "water_level",
        [
            "уровень воды",
            "су деңгей",
            "water level",
        ],
    ),
    (
        "discharge",
        [
            "расход воды",
            "су өтім",
            "су шығы",
            "discharge",
            "flow rate",
        ],
    ),
    (
        "inflow",
        [
            "приток",
            "ағын",
            "inflow",
        ],
    ),
    (
        "release",
        [
            "сброс",
            "төгім",
            "release",
            "outflow",
        ],
    ),
    (
        "capacity",
        [
            "мощност",
            "қуат",
            "capacity",
        ],
    ),
    (
        "volume",
        [
            "объем",
            "объём",
            "көлем",
            "volume",
        ],
    ),
]


SUPPORTED_KINDS = {
    "text_block",
    "ocr_text_block",
    "reconstructed_text_block",
}


def _number(value: str):
    text = value.replace(
        ",",
        ".",
    )

    try:
        parsed = float(
            text
        )
    except ValueError:
        return None

    if parsed.is_integer():
        return int(
            parsed
        )

    return parsed


def _date_from_text(
    text: str,
) -> date | None:
    match = DATE_RE.search(
        text
    )

    if not match:
        return None

    day, month, year = map(
        int,
        match.groups(),
    )

    try:
        return date(
            year,
            month,
            day,
        )
    except ValueError:
        return None


def _parameter_from_context(
    text: str,
) -> tuple[str, float]:
    lowered = (
        text.casefold()
    )

    for parameter, hints in (
        PARAMETER_HINTS
    ):
        if any(
            hint
            in lowered
            for hint
            in hints
        ):
            return (
                parameter,
                0.78,
            )

    return (
        "unclassified_numeric_mention",
        0.45,
    )


def _looks_corrupted(
    text: str,
) -> bool:
    if not text:
        return False

    latin = sum(
        char.isascii()
        and char.isalpha()
        for char
        in text
    )

    cyrillic = sum(
        "\u0400"
        <= char
        <= "\u04FF"
        for char
        in text
    )

    weird_tokens = len(
        re.findall(
            r"\b[A-Za-z]{1,2}\d+[A-Za-z]?\b",
            text,
        )
    )

    return (
        weird_tokens >= 2
        or (
            latin > 25
            and cyrillic == 0
        )
    )


def _method_for_kind(
    kind: str,
) -> str:
    if (
        kind
        == "ocr_text_block"
    ):
        return (
            "ocr_text_regex"
        )

    if (
        kind
        == "reconstructed_text_block"
    ):
        return (
            "reconstructed_text_regex"
        )

    return "text_regex"


def _confidence_multiplier(
    kind: str,
) -> float:
    if (
        kind
        == "ocr_text_block"
    ):
        return 0.92

    if (
        kind
        == "reconstructed_text_block"
    ):
        return 0.88

    return 1.0


class TextFactExtractor:
    def extract(
        self,
        unit: EvidenceUnit,
        *,
        publication_date: date | None = None,
        region: str | None = None,
    ) -> list[CandidateFact]:
        if (
            unit.kind
            not in SUPPORTED_KINDS
        ):
            return []

        text = (
            unit.text
            or ""
        ).strip()

        if not text:
            return []

        facts = []

        local_date = (
            _date_from_text(
                text
            )
            or publication_date
        )

        corrupted = (
            _looks_corrupted(
                text
            )
        )

        for (
            pattern,
            unit_name,
        ) in UNIT_PATTERNS:
            for match in (
                pattern.finditer(
                    text
                )
            ):
                raw_value = (
                    match.group(
                        "value"
                    )
                )

                value = _number(
                    raw_value
                )

                if value is None:
                    continue

                start = max(
                    0,
                    match.start()
                    - 180,
                )

                end = min(
                    len(text),
                    match.end()
                    + 180,
                )

                context = text[
                    start:end
                ]

                (
                    parameter,
                    base_confidence,
                ) = (
                    _parameter_from_context(
                        context
                    )
                )

                confidence = (
                    base_confidence
                    * (
                        0.55
                        if corrupted
                        else 1.0
                    )
                    * (
                        _confidence_multiplier(
                            unit.kind
                        )
                    )
                )

                flags = []

                if corrupted:
                    flags.append(
                        "CORRUPT_TEXT_ENCODING"
                    )

                if (
                    parameter
                    == "unclassified_numeric_mention"
                ):
                    flags.append(
                        "UNCLASSIFIED_PARAMETER"
                    )

                facts.append(
                    CandidateFact(
                        asset_id=(
                            unit.asset_id
                        ),
                        domain="text",
                        parameter=parameter,
                        value=value,
                        value_text=(
                            match.group(
                                0
                            )
                        ),
                        unit=unit_name,
                        observation_date=(
                            local_date
                        ),
                        region=region,
                        confidence=max(
                            0.0,
                            min(
                                1.0,
                                confidence,
                            ),
                        ),
                        extraction_method=(
                            _method_for_kind(
                                unit.kind
                            )
                        ),
                        evidence=[
                            FactEvidenceRef(
                                evidence_id=(
                                    unit
                                    .evidence_id
                                ),
                                kind=(
                                    unit.kind
                                ),
                                locator=(
                                    unit.locator
                                ),
                            )
                        ],
                        quality_flags=(
                            flags
                        ),
                        metadata={
                            "context":
                            context,

                            "raw_text":
                            text,

                            "source_evidence_kind":
                            unit.kind,

                            "reconstruction_type":
                            unit.metadata.get(
                                "reconstruction_type"
                            ),
                        },
                    )
                )

        return facts
