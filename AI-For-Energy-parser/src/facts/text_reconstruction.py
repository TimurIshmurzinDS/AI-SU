from __future__ import annotations

from collections import defaultdict

from src.extraction.evidence_models import EvidenceUnit
from src.extraction.evidence_store import EvidenceStore
from src.extraction.models import SourceLocator


RECONSTRUCTED_KIND = "reconstructed_text_block"


def _bbox(unit: EvidenceUnit):
    if (
        unit.locator is None
        or unit.locator.bbox is None
        or len(unit.locator.bbox) != 4
    ):
        return None

    return [
        float(value)
        for value
        in unit.locator.bbox
    ]


def _page(unit: EvidenceUnit) -> int:
    if (
        unit.locator
        and unit.locator.page
        is not None
    ):
        return int(
            unit.locator.page
        )

    return 0


def _reading_key(unit: EvidenceUnit):
    bbox = _bbox(unit)

    if bbox is None:
        return (
            _page(unit),
            10**9,
            10**9,
        )

    x0, y0, _, _ = bbox

    return (
        _page(unit),
        round(y0, 1),
        round(x0, 1),
    )


def _union_bbox(
    units: list[EvidenceUnit],
):
    boxes = [
        _bbox(unit)
        for unit in units
    ]

    boxes = [
        box
        for box in boxes
        if box is not None
    ]

    if not boxes:
        return None

    return [
        min(
            box[0]
            for box
            in boxes
        ),
        min(
            box[1]
            for box
            in boxes
        ),
        max(
            box[2]
            for box
            in boxes
        ),
        max(
            box[3]
            for box
            in boxes
        ),
    ]


def merge_reconstructed_evidence(
    existing: list[EvidenceUnit],
    generated: list[EvidenceUnit],
) -> list[EvidenceUnit]:
    preserved = [
        unit
        for unit
        in existing
        if unit.kind
        != RECONSTRUCTED_KIND
    ]

    return (
        preserved
        + generated
    )


class OCRTextReconstructor:
    """
    Build contextual text evidence from neighbouring OCR blocks.

    OCR engines often split one sentence / visual row into several blocks.
    The reconstructor creates overlapping windows while preserving page/bbox and
    parent evidence IDs. It does NOT replace OCR or native text evidence.
    """

    def __init__(
        self,
        *,
        window_size: int = 3,
        max_chars: int = 1800,
    ):
        self.window_size = max(
            2,
            int(window_size),
        )

        self.max_chars = max(
            300,
            int(max_chars),
        )

    def reconstruct(
        self,
        evidence: list[EvidenceUnit],
    ) -> list[EvidenceUnit]:
        by_page = defaultdict(list)

        for unit in evidence:
            if (
                unit.kind
                != "ocr_text_block"
            ):
                continue

            text = (
                unit.text
                or ""
            ).strip()

            if not text:
                continue

            by_page[
                _page(unit)
            ].append(unit)

        generated = []

        for page, units in sorted(
            by_page.items()
        ):
            units = sorted(
                units,
                key=_reading_key,
            )

            # 1. Page-level reading-order context.
            page_text = "\n".join(
                (
                    unit.text
                    or ""
                ).strip()
                for unit in units
                if (
                    unit.text
                    or ""
                ).strip()
            )

            if page_text:
                generated.append(
                    EvidenceUnit(
                        asset_id=(
                            units[0].asset_id
                        ),
                        kind=(
                            RECONSTRUCTED_KIND
                        ),
                        content={
                            "text":
                            page_text,

                            "reconstruction_type":
                            "ocr_page",

                            "parent_evidence_ids":
                            [
                                unit.evidence_id
                                for unit
                                in units
                            ],
                        },
                        text=page_text,
                        locator=(
                            SourceLocator(
                                asset_id=(
                                    units[0]
                                    .asset_id
                                ),
                                page=(
                                    page
                                    if page
                                    > 0
                                    else None
                                ),
                                bbox=(
                                    _union_bbox(
                                        units
                                    )
                                ),
                            )
                        ),
                        parser_name=(
                            "ocr_text_reconstructor"
                        ),
                        source_format=(
                            units[0]
                            .source_format
                        ),
                        extraction_confidence=0.78,
                        metadata={
                            "reconstruction_type":
                            "ocr_page",

                            "parent_evidence_ids":
                            [
                                unit.evidence_id
                                for unit
                                in units
                            ],

                            "parent_count":
                            len(units),
                        },
                    )
                )

            # 2. Overlapping local windows. These recover sentences / labels
            # broken across adjacent OCR blocks without forcing the whole page
            # into every fact's context.
            if len(units) < 2:
                continue

            for start in range(
                0,
                len(units) - 1,
            ):
                selected = []

                for offset in range(
                    self.window_size
                ):
                    index = (
                        start
                        + offset
                    )

                    if index >= len(
                        units
                    ):
                        break

                    candidate = (
                        units[index]
                    )

                    prospective = (
                        "\n".join(
                            [
                                *[
                                    (
                                        unit.text
                                        or ""
                                    ).strip()
                                    for unit
                                    in selected
                                ],
                                (
                                    candidate.text
                                    or ""
                                ).strip(),
                            ]
                        )
                    )

                    if (
                        selected
                        and len(
                            prospective
                        )
                        > self.max_chars
                    ):
                        break

                    selected.append(
                        candidate
                    )

                if len(selected) < 2:
                    continue

                text = "\n".join(
                    (
                        unit.text
                        or ""
                    ).strip()
                    for unit
                    in selected
                    if (
                        unit.text
                        or ""
                    ).strip()
                )

                if not text:
                    continue

                generated.append(
                    EvidenceUnit(
                        asset_id=(
                            selected[0]
                            .asset_id
                        ),
                        kind=(
                            RECONSTRUCTED_KIND
                        ),
                        content={
                            "text":
                            text,

                            "reconstruction_type":
                            "ocr_window",

                            "parent_evidence_ids":
                            [
                                unit.evidence_id
                                for unit
                                in selected
                            ],
                        },
                        text=text,
                        locator=(
                            SourceLocator(
                                asset_id=(
                                    selected[0]
                                    .asset_id
                                ),
                                page=(
                                    page
                                    if page
                                    > 0
                                    else None
                                ),
                                bbox=(
                                    _union_bbox(
                                        selected
                                    )
                                ),
                            )
                        ),
                        parser_name=(
                            "ocr_text_reconstructor"
                        ),
                        source_format=(
                            selected[0]
                            .source_format
                        ),
                        extraction_confidence=0.76,
                        metadata={
                            "reconstruction_type":
                            "ocr_window",

                            "parent_evidence_ids":
                            [
                                unit.evidence_id
                                for unit
                                in selected
                            ],

                            "parent_count":
                            len(selected),

                            "window_start":
                            start,
                        },
                    )
                )

        return generated


class TextReconstructionService:
    def __init__(
        self,
        evidence_store: EvidenceStore | None = None,
    ):
        self.evidence_store = (
            evidence_store
            or EvidenceStore()
        )

        self.reconstructor = (
            OCRTextReconstructor()
        )

    def ensure(
        self,
        asset_id: str,
        evidence: list[EvidenceUnit] | None = None,
    ) -> tuple[
        list[EvidenceUnit],
        dict,
    ]:
        evidence = (
            evidence
            if evidence is not None
            else self.evidence_store.load(
                asset_id
            )
        )

        ocr_count = sum(
            unit.kind
            == "ocr_text_block"
            for unit
            in evidence
        )

        generated = (
            self.reconstructor
            .reconstruct(
                evidence
            )
        )

        merged = (
            merge_reconstructed_evidence(
                evidence,
                generated,
            )
        )

        if (
            generated
            or any(
                unit.kind
                == RECONSTRUCTED_KIND
                for unit
                in evidence
            )
        ):
            self.evidence_store.save(
                asset_id,
                merged,
            )

        stats = {
            "ocr_text_blocks":
            ocr_count,

            "reconstructed_blocks":
            len(generated),

            "reconstruction_available":
            bool(generated),
        }

        return (
            merged,
            stats,
        )
