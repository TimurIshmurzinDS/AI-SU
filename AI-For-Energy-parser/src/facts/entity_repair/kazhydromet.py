from __future__ import annotations

import math
import re
from collections import Counter, OrderedDict, defaultdict
from copy import deepcopy
from dataclasses import dataclass

from src.extraction.evidence_models import EvidenceUnit
from src.facts.entity_repair.base import EntityRepairAdapter
from src.facts.models import CandidateFact, FactEvidenceRef
from src.ingestion.models import SourceAsset


NUMBER_AT_START = re.compile(
    r"^\s*[|/\\()\[\]{}:;,-]*\s*"
    r"(?P<value>[+-]?\d+(?:[.,]\d+)?)"
)

LETTERS = re.compile(
    r"[A-Za-zА-Яа-яЁёӘәІіҢңҒғҮүҰұҚқӨөҺһ]"
)

CYRILLIC = re.compile(
    r"[А-Яа-яЁёӘәІіҢңҒғҮүҰұҚқӨөҺһ]"
)

HEADER_HINTS = (
    "гидролог",
    "бекеттер",
    "пост",
    "уровень воды",
    "су деңгей",
    "расход",
    "су өт",
    "состояние",
    "қалыңды",
    "название",
    "атауы",
    "объем",
    "объём",
    "көлем",
    "приток",
    "сброс",
    "төгім",
    "бюллет",
    "мониторинг",
    "мәлімет",
    "министер",
    "қазгидромет",
    "казгидромет",
    "тел:",
    "тараз к., шымкент",
    "ескерту:",
    "примечание:",
    "республик",
    "филиал",
)

ENTITY_HINTS = (
    " өз",
    "өз.",
    "р.",
    "река",
    "гэс",
    "канал",
    "су қой",
    "водохрани",
    "қ.",
    "с.",
    "а.",
)

PARAMETER_ORDER = {
    "hydrology": [
        "critical_level",
        "water_level",
        "water_level_change",
        "discharge",
    ],
    "reservoir": [
        "normal_level",
        "normal_volume",
        "actual_level",
        "actual_volume",
        "inflow",
        "release",
    ],
}


@dataclass
class OCRRowCandidate:
    name: str
    values: list[float]
    evidence: EvidenceUnit
    page: int
    order: int
    bbox: list[float] | None


@dataclass
class StructuredRow:
    key: tuple
    indices: list[int]
    domain: str
    page: int | None
    row: int | None
    bbox: list[float] | None
    values: list[float]
    values_by_parameter: dict[str, float]
    old_name: str
    order: int


@dataclass
class Match:
    structured_index: int
    ocr_index: int
    score: float
    overlap: int
    positional: int
    anchor_match: bool
    anchor_unique: bool
    spatial_bonus: float
    order_bonus: float
    reason: str


def _normalize_name(
    value: str,
) -> str:
    text = " ".join(
        str(value).strip().split()
    )

    return text.strip(
        " |;,:"
    )


def _entity_key(
    value: str | None,
) -> str | None:
    if not value:
        return None

    return " ".join(
        value.casefold().split()
    )


def _page_from_locator(
    locator,
) -> int | None:
    if (
        locator is not None
        and locator.page
        is not None
    ):
        return int(
            locator.page
        )

    return None


def _bbox_from_locator(
    locator,
) -> list[float] | None:
    if (
        locator is None
        or locator.bbox is None
        or len(locator.bbox) != 4
    ):
        return None

    try:
        return [
            float(value)
            for value
            in locator.bbox
        ]
    except Exception:
        return None


def _ocr_sort_key(
    unit: EvidenceUnit,
):
    page = (
        _page_from_locator(
            unit.locator
        )
        or 0
    )

    bbox = (
        _bbox_from_locator(
            unit.locator
        )
    )

    if bbox:
        return (
            page,
            round(
                bbox[1],
                1,
            ),
            round(
                bbox[0],
                1,
            ),
        )

    return (
        page,
        10**9,
        10**9,
    )


def _parse_number(
    text: str,
) -> float | None:
    match = (
        NUMBER_AT_START.match(
            text
        )
    )

    if not match:
        return None

    raw = (
        match.group(
            "value"
        )
        .replace(
            ",",
            ".",
        )
    )

    try:
        return float(
            raw
        )
    except ValueError:
        return None


def _value_key(
    value: float,
) -> float:
    return round(
        float(value),
        4,
    )


def _is_header(
    text: str,
) -> bool:
    lowered = (
        text.casefold()
    )

    return any(
        hint in lowered
        for hint
        in HEADER_HINTS
    )


def _name_quality(
    text: str,
) -> float:
    text = (
        _normalize_name(
            text
        )
    )

    letters = (
        LETTERS.findall(
            text
        )
    )

    if len(
        letters
    ) < 3:
        return 0.0

    cyrillic = len(
        CYRILLIC.findall(
            text
        )
    )

    cyrillic_ratio = (
        cyrillic
        / max(
            1,
            len(
                letters
            ),
        )
    )

    lowered = (
        text.casefold()
    )

    entity_hint = (
        1.0
        if any(
            hint in lowered
            for hint
            in ENTITY_HINTS
        )
        else 0.0
    )

    weird = len(
        re.findall(
            r"[<>\\^_=]{1,}|"
            r"\b[A-Za-z]{1,2}\d+[A-Za-z]*\b",
            text,
        )
    )

    weird_penalty = min(
        0.35,
        weird * 0.08,
    )

    length_bonus = (
        0.10
        if 5
        <= len(
            text
        )
        <= 100
        else 0.0
    )

    return max(
        0.0,
        min(
            1.0,
            (
                0.70
                * cyrillic_ratio
                + 0.20
                * entity_hint
                + length_bonus
                - weird_penalty
            ),
        ),
    )


def _looks_like_entity_name(
    text: str,
) -> bool:
    text = (
        _normalize_name(
            text
        )
    )

    if (
        len(text) < 4
        or len(text) > 140
        or _is_header(
            text
        )
        or _parse_number(
            text
        )
        is not None
    ):
        return False

    if (
        len(
            LETTERS.findall(
                text
            )
        )
        < 3
    ):
        return False

    # We explicitly want OCR to repair mojibake-like native names, therefore
    # the proposed replacement itself must be mostly readable Cyrillic.
    return (
        _name_quality(
            text
        )
        >= 0.48
    )


def _flatten_ocr_lines(
    evidence: list[EvidenceUnit],
) -> dict[
    int,
    list[
        tuple[
            str,
            EvidenceUnit,
            list[float] | None,
        ]
    ],
]:
    pages = defaultdict(
        list
    )

    units = sorted(
        (
            unit
            for unit
            in evidence
            if (
                unit.kind
                == "ocr_text_block"
            )
        ),
        key=_ocr_sort_key,
    )

    for unit in units:
        page = (
            _page_from_locator(
                unit.locator
            )
            or 0
        )

        bbox = (
            _bbox_from_locator(
                unit.locator
            )
        )

        for raw_line in (
            unit.text
            or ""
        ).splitlines():
            line = (
                _normalize_name(
                    raw_line
                )
            )

            if line:
                pages[
                    page
                ].append(
                    (
                        line,
                        unit,
                        bbox,
                    )
                )

    return pages


def _build_ocr_candidates(
    evidence: list[EvidenceUnit],
) -> list[
    OCRRowCandidate
]:
    pages = (
        _flatten_ocr_lines(
            evidence
        )
    )

    candidates = []

    for page, lines in (
        sorted(
            pages.items()
        )
    ):
        order = 0

        for index, (
            line,
            unit,
            bbox,
        ) in enumerate(
            lines
        ):
            if not (
                _looks_like_entity_name(
                    line
                )
            ):
                continue

            values = []

            # Read values after the label until a new good entity label
            # appears. A maximum window prevents a heading from consuming a
            # whole page when OCR is poor.
            for offset in range(
                1,
                13,
            ):
                target = (
                    index
                    + offset
                )

                if target >= len(
                    lines
                ):
                    break

                next_line = (
                    lines[
                        target
                    ][0]
                )

                if (
                    values
                    and _looks_like_entity_name(
                        next_line
                    )
                ):
                    break

                parsed = (
                    _parse_number(
                        next_line
                    )
                )

                if parsed is not None:
                    values.append(
                        parsed
                    )

                if len(
                    values
                ) >= 6:
                    break

            # A single number is useful as a unique anchor; zero values are not
            # useful enough to create a row candidate by themselves.
            if not values:
                continue

            if (
                len(values) == 1
                and math.isclose(
                    values[0],
                    0.0,
                    abs_tol=1e-9,
                )
            ):
                continue

            candidates.append(
                OCRRowCandidate(
                    name=line,
                    values=values,
                    evidence=unit,
                    page=page,
                    order=order,
                    bbox=bbox,
                )
            )

            order += 1

    return candidates


def _structured_group_key(
    fact: CandidateFact,
):
    table_id = None
    row = None
    page = None

    for item in (
        fact.evidence
    ):
        if not item.locator:
            continue

        table_id = (
            item.locator.table_id
            or table_id
        )

        if (
            item.locator.row
            is not None
        ):
            row = (
                item.locator.row
            )

        if (
            item.locator.page
            is not None
        ):
            page = (
                item.locator.page
            )

    return (
        fact.domain,
        page,
        table_id,
        row,
        fact.entity_raw,
    )


def _fact_number(
    fact: CandidateFact,
) -> float | None:
    value = (
        fact.value
    )

    if isinstance(
        value,
        bool,
    ):
        return None

    if isinstance(
        value,
        (
            int,
            float,
        ),
    ):
        return float(
            value
        )

    if isinstance(
        value,
        str,
    ):
        try:
            return float(
                value.replace(
                    ",",
                    ".",
                )
            )
        except ValueError:
            return None

    return None


def _structured_rows(
    facts: list[CandidateFact],
) -> list[
    StructuredRow
]:
    grouped = OrderedDict()

    for index, fact in enumerate(
        facts
    ):
        if (
            fact.extraction_method
            != "kazhydromet_table_evidence"
            or fact.domain
            not in {
                "hydrology",
                "reservoir",
            }
            or not fact.entity_raw
        ):
            continue

        key = (
            _structured_group_key(
                fact
            )
        )

        grouped.setdefault(
            key,
            [],
        ).append(
            index
        )

    result = []

    per_page_order = Counter()

    for key, indices in (
        grouped.items()
    ):
        first = (
            facts[
                indices[0]
            ]
        )

        page = None
        row = None
        bbox = None

        for item in (
            first.evidence
        ):
            if not item.locator:
                continue

            page = (
                _page_from_locator(
                    item.locator
                )
                if page is None
                else page
            )

            row = (
                item.locator.row
                if (
                    row is None
                    and item.locator.row
                    is not None
                )
                else row
            )

            bbox = (
                _bbox_from_locator(
                    item.locator
                )
                or bbox
            )

        values_by_parameter = {}

        for index in indices:
            fact = (
                facts[index]
            )

            numeric = (
                _fact_number(
                    fact
                )
            )

            if (
                numeric
                is not None
            ):
                values_by_parameter[
                    fact.parameter
                ] = numeric

        ordered_parameters = (
            PARAMETER_ORDER.get(
                first.domain,
                [],
            )
        )

        values = [
            values_by_parameter[
                parameter
            ]
            for parameter
            in ordered_parameters
            if parameter
            in values_by_parameter
        ]

        # Preserve useful unknown numeric parameters after the known columns.
        for parameter, value in (
            values_by_parameter
            .items()
        ):
            if (
                parameter
                not in ordered_parameters
            ):
                values.append(
                    value
                )

        page_key = (
            page
            if page is not None
            else -1
        )

        result.append(
            StructuredRow(
                key=key,
                indices=indices,
                domain=(
                    first.domain
                ),
                page=page,
                row=(
                    int(row)
                    if row
                    is not None
                    else None
                ),
                bbox=bbox,
                values=values,
                values_by_parameter=(
                    values_by_parameter
                ),
                old_name=(
                    first.entity_raw
                ),
                order=(
                    per_page_order[
                        page_key
                    ]
                ),
            )
        )

        per_page_order[
            page_key
        ] += 1

    return result


def _multiset_overlap(
    left: list[float],
    right: list[float],
) -> int:
    a = Counter(
        _value_key(
            value
        )
        for value
        in left
    )

    b = Counter(
        _value_key(
            value
        )
        for value
        in right
    )

    return sum(
        min(
            count,
            b.get(
                value,
                0,
            ),
        )
        for value, count
        in a.items()
    )


def _positional_matches(
    structured: list[float],
    ocr: list[float],
) -> int:
    # Exact same-column matches first.
    direct = sum(
        _value_key(
            left
        )
        == _value_key(
            right
        )
        for left, right
        in zip(
            structured,
            ocr,
        )
    )

    # OCR may miss a blank column. Also count ordered subsequence matches.
    subsequence = 0
    start = 0

    for left in structured:
        key = (
            _value_key(
                left
            )
        )

        for index in range(
            start,
            len(
                ocr
            ),
        ):
            if (
                _value_key(
                    ocr[
                        index
                    ]
                )
                == key
            ):
                subsequence += 1
                start = (
                    index
                    + 1
                )
                break

    return max(
        direct,
        subsequence,
    )


def _y_center(
    bbox: list[float] | None,
) -> float | None:
    if not bbox:
        return None

    return (
        float(
            bbox[1]
        )
        + float(
            bbox[3]
        )
    ) / 2.0


def _spatial_bonus(
    structured: StructuredRow,
    ocr: OCRRowCandidate,
) -> float:
    sy = (
        _y_center(
            structured.bbox
        )
    )

    oy = (
        _y_center(
            ocr.bbox
        )
    )

    if (
        sy is None
        or oy is None
    ):
        return 0.0

    distance = abs(
        sy
        - oy
    )

    if distance <= 8:
        return 1.0

    if distance <= 20:
        return 0.7

    if distance <= 40:
        return 0.35

    return 0.0


def _order_bonus(
    structured: StructuredRow,
    ocr: OCRRowCandidate,
) -> float:
    distance = abs(
        structured.order
        - ocr.order
    )

    if distance == 0:
        return 0.45

    if distance == 1:
        return 0.20

    return 0.0


def _anchor_value(
    structured: StructuredRow,
) -> float | None:
    # Critical/normal level is generally the first stable numeric column.
    if structured.values:
        return (
            structured.values[0]
        )

    return None


def _anchor_is_unique(
    row_index: int,
    candidate_index: int,
    structured_rows: list[StructuredRow],
    ocr_rows: list[OCRRowCandidate],
) -> bool:
    row = (
        structured_rows[
            row_index
        ]
    )

    candidate = (
        ocr_rows[
            candidate_index
        ]
    )

    anchor = (
        _anchor_value(
            row
        )
    )

    if (
        anchor is None
        or not candidate.values
        or _value_key(
            candidate.values[0]
        )
        != _value_key(
            anchor
        )
    ):
        return False

    structured_same = sum(
        1
        for other in (
            structured_rows
        )
        if (
            other.page
            == row.page
            and _anchor_value(
                other
            )
            is not None
            and _value_key(
                _anchor_value(
                    other
                )
            )
            == _value_key(
                anchor
            )
        )
    )

    ocr_same = sum(
        1
        for other in (
            ocr_rows
        )
        if (
            other.page
            == candidate.page
            and other.values
            and _value_key(
                other.values[0]
            )
            == _value_key(
                anchor
            )
        )
    )

    return (
        structured_same == 1
        and ocr_same == 1
    )


def _score_match(
    row_index: int,
    candidate_index: int,
    structured_rows: list[StructuredRow],
    ocr_rows: list[OCRRowCandidate],
) -> Match | None:
    structured = (
        structured_rows[
            row_index
        ]
    )

    ocr = (
        ocr_rows[
            candidate_index
        ]
    )

    if (
        structured.page
        is not None
        and ocr.page
        != structured.page
    ):
        return None

    if not (
        structured.values
        and ocr.values
    ):
        return None

    overlap = (
        _multiset_overlap(
            structured.values,
            ocr.values,
        )
    )

    positional = (
        _positional_matches(
            structured.values,
            ocr.values,
        )
    )

    anchor = (
        _anchor_value(
            structured
        )
    )

    anchor_match = (
        anchor
        is not None
        and bool(
            ocr.values
        )
        and _value_key(
            anchor
        )
        == _value_key(
            ocr.values[0]
        )
    )

    anchor_unique = (
        _anchor_is_unique(
            row_index,
            candidate_index,
            structured_rows,
            ocr_rows,
        )
        if anchor_match
        else False
    )

    spatial = (
        _spatial_bonus(
            structured,
            ocr,
        )
    )

    order = (
        _order_bonus(
            structured,
            ocr,
        )
    )

    score = (
        overlap * 2.2
        + positional * 1.4
        + (
            1.5
            if anchor_match
            else 0.0
        )
        + (
            1.5
            if anchor_unique
            else 0.0
        )
        + spatial
        + order
    )

    if (
        overlap >= 2
        and positional >= 1
    ):
        reason = (
            "strong_numeric_signature"
        )

    elif (
        anchor_match
        and anchor_unique
        and overlap >= 1
        and (
            spatial >= 0.35
            or order >= 0.20
            or len(
                ocr.values
            ) >= 2
        )
    ):
        reason = (
            "unique_numeric_anchor"
        )

    else:
        return None

    return Match(
        structured_index=(
            row_index
        ),
        ocr_index=(
            candidate_index
        ),
        score=score,
        overlap=overlap,
        positional=positional,
        anchor_match=(
            anchor_match
        ),
        anchor_unique=(
            anchor_unique
        ),
        spatial_bonus=(
            spatial
        ),
        order_bonus=(
            order
        ),
        reason=reason,
    )


def _safe_matches(
    structured_rows: list[StructuredRow],
    ocr_rows: list[OCRRowCandidate],
) -> tuple[
    list[Match],
    set[int],
]:
    possible = []

    by_structured = defaultdict(
        list
    )

    by_ocr = defaultdict(
        list
    )

    for row_index in range(
        len(
            structured_rows
        )
    ):
        for candidate_index in range(
            len(
                ocr_rows
            )
        ):
            match = (
                _score_match(
                    row_index,
                    candidate_index,
                    structured_rows,
                    ocr_rows,
                )
            )

            if match is None:
                continue

            possible.append(
                match
            )

            by_structured[
                row_index
            ].append(
                match
            )

            by_ocr[
                candidate_index
            ].append(
                match
            )

    accepted = []

    ambiguous = set()

    for row_index, matches in (
        by_structured.items()
    ):
        matches = sorted(
            matches,
            key=lambda item: (
                item.score
            ),
            reverse=True,
        )

        best = (
            matches[0]
        )

        if (
            len(matches) > 1
            and (
                best.score
                - matches[1].score
            )
            < 1.0
        ):
            ambiguous.add(
                row_index
            )

            continue

        reverse = sorted(
            by_ocr[
                best.ocr_index
            ],
            key=lambda item: (
                item.score
            ),
            reverse=True,
        )

        if (
            not reverse
            or reverse[0]
            .structured_index
            != row_index
        ):
            ambiguous.add(
                row_index
            )

            continue

        if (
            len(reverse) > 1
            and (
                reverse[0].score
                - reverse[1].score
            )
            < 1.0
        ):
            ambiguous.add(
                row_index
            )

            continue

        accepted.append(
            best
        )

    # Absolute uniqueness in case two accepted matches somehow target one OCR
    # candidate after filtering.
    target_counts = Counter(
        match.ocr_index
        for match
        in accepted
    )

    final = []

    for match in accepted:
        if (
            target_counts[
                match.ocr_index
            ]
            != 1
        ):
            ambiguous.add(
                match
                .structured_index
            )

            continue

        final.append(
            match
        )

    return (
        final,
        ambiguous,
    )


def _append_ocr_evidence(
    fact: CandidateFact,
    unit: EvidenceUnit,
):
    seen = {
        item.evidence_id
        for item
        in fact.evidence
    }

    if (
        unit.evidence_id
        in seen
    ):
        return

    fact.evidence.append(
        FactEvidenceRef(
            evidence_id=(
                unit.evidence_id
            ),
            kind=unit.kind,
            locator=(
                unit.locator
            ),
        )
    )


class KazhydrometOCREntityRepair(
    EntityRepairAdapter
):
    """
    Partial, conservative entity repair.

    Measurements stay sourced from layout/table extraction.
    OCR contributes only the entity label.

    Matching uses:
    - same page;
    - numeric fingerprint overlap;
    - ordered numeric agreement;
    - unique first-column anchor;
    - optional bbox proximity;
    - weak relative-row-order evidence.

    A match must be unique in BOTH directions. Missing OCR rows do not shift
    later assignments.
    """

    name = (
        "kazhydromet_ocr_entity_repair"
    )

    priority = 100

    def supports(
        self,
        asset: SourceAsset,
    ) -> bool:
        return (
            bool(
                asset.source_name
            )
            and asset.source_name
            .casefold()
            .strip()
            == "kazhydromet"
        )

    def repair(
        self,
        asset: SourceAsset,
        evidence: list[EvidenceUnit],
        facts: list[CandidateFact],
    ):
        facts = [
            deepcopy(
                fact
            )
            for fact
            in facts
        ]

        structured_rows = (
            _structured_rows(
                facts
            )
        )

        ocr_rows = (
            _build_ocr_candidates(
                evidence
            )
        )

        if not structured_rows:
            return (
                facts,
                {
                    "status":
                    "no_structured_entities",

                    "structured_entities":
                    0,

                    "ocr_row_candidates":
                    len(
                        ocr_rows
                    ),

                    "repaired_entities":
                    0,
                },
            )

        if not ocr_rows:
            return (
                facts,
                {
                    "status":
                    "no_ocr_row_candidates",

                    "structured_entities":
                    len(
                        structured_rows
                    ),

                    "ocr_row_candidates":
                    0,

                    "repaired_entities":
                    0,
                },
            )

        (
            matches,
            ambiguous,
        ) = (
            _safe_matches(
                structured_rows,
                ocr_rows,
            )
        )

        repaired = 0
        strong = 0
        anchor = 0
        repaired_rows = set()

        for match in matches:
            row = (
                structured_rows[
                    match
                    .structured_index
                ]
            )

            ocr = (
                ocr_rows[
                    match
                    .ocr_index
                ]
            )

            new_quality = (
                _name_quality(
                    ocr.name
                )
            )

            old_quality = (
                _name_quality(
                    row.old_name
                )
            )

            # Do not replace an already readable entity with a weaker OCR name.
            if (
                new_quality
                < 0.48
                or (
                    old_quality
                    >= 0.60
                    and new_quality
                    <= (
                        old_quality
                        + 0.05
                    )
                )
            ):
                continue

            flag = (
                "ENTITY_REPAIR_STRONG_NUMERIC_SIGNATURE"
                if (
                    match.reason
                    == "strong_numeric_signature"
                )
                else (
                    "ENTITY_REPAIR_UNIQUE_NUMERIC_ANCHOR"
                )
            )

            for fact_index in (
                row.indices
            ):
                fact = (
                    facts[
                        fact_index
                    ]
                )

                fact.metadata[
                    "entity_raw_before_ocr_repair"
                ] = (
                    fact.entity_raw
                )

                fact.metadata[
                    "entity_repair_method"
                ] = (
                    self.name
                )

                fact.metadata[
                    "entity_repair_score"
                ] = round(
                    match.score,
                    4,
                )

                fact.metadata[
                    "entity_repair_numeric_overlap"
                ] = (
                    match.overlap
                )

                fact.metadata[
                    "entity_repair_positional_matches"
                ] = (
                    match.positional
                )

                fact.metadata[
                    "entity_repair_ocr_values"
                ] = [
                    float(value)
                    for value
                    in ocr.values
                ]

                fact.metadata[
                    "entity_repair_structured_values"
                ] = [
                    float(value)
                    for value
                    in row.values
                ]

                fact.entity_raw = (
                    ocr.name
                )

                fact.entity_key = (
                    _entity_key(
                        ocr.name
                    )
                )

                fact.quality_flags = sorted(
                    set(
                        [
                            current
                            for current
                            in fact
                            .quality_flags
                            if current
                            != "NEEDS_ENTITY_REVIEW"
                        ]
                        + [
                            "ENTITY_REPAIRED_FROM_OCR",
                            flag,
                        ]
                    )
                )

                _append_ocr_evidence(
                    fact,
                    ocr.evidence,
                )

            repaired += 1
            repaired_rows.add(
                match
                .structured_index
            )

            if (
                match.reason
                == "strong_numeric_signature"
            ):
                strong += 1
            else:
                anchor += 1

        review = 0

        for row_index, row in enumerate(
            structured_rows
        ):
            if (
                row_index
                in repaired_rows
            ):
                continue

            old_quality = (
                _name_quality(
                    row.old_name
                )
            )

            if (
                old_quality
                >= 0.60
            ):
                continue

            review += 1

            for fact_index in (
                row.indices
            ):
                fact = (
                    facts[
                        fact_index
                    ]
                )

                fact.quality_flags = sorted(
                    set(
                        fact.quality_flags
                        + [
                            "NEEDS_ENTITY_REVIEW"
                        ]
                        + (
                            [
                                "AMBIGUOUS_ENTITY_REPAIR"
                            ]
                            if row_index
                            in ambiguous
                            else []
                        )
                    )
                )

        total = len(
            structured_rows
        )

        if repaired == total:
            status = "repaired"

        elif repaired > 0:
            status = "partial_repair"

        else:
            status = "no_safe_matches"

        return (
            facts,
            {
                "status":
                status,

                "structured_entities":
                total,

                "ocr_row_candidates":
                len(
                    ocr_rows
                ),

                "repaired_entities":
                repaired,

                "strong_signature_matches":
                strong,

                "unique_anchor_matches":
                anchor,

                "ambiguous_entities":
                len(
                    ambiguous
                ),

                "review_entities":
                review,
            },
        )
