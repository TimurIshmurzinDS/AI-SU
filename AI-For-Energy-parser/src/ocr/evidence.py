from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pymupdf

from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.extraction.evidence_store import (
    EvidenceStore,
)
from src.extraction.models import (
    SourceLocator,
)
from src.ingestion.models import (
    SourceAsset,
)
from src.ocr.doctor import doctor
from src.ocr.models import OCRConfig


MIN_OCR_BLOCK_WIDTH = 3.0
MIN_OCR_BLOCK_HEIGHT = 3.0


@contextmanager
def _quiet_native_ocr_stderr():
    """Hide noisy native Tesseract line diagnostics unless explicitly enabled."""
    if str(os.getenv("HYDRO_OCR_VERBOSE", "")).strip().lower() in {"1", "true", "yes", "on"}:
        yield
        return

    try:
        stderr_fd = sys.stderr.fileno()
        saved_fd = os.dup(stderr_fd)
    except Exception:
        yield
        return

    try:
        with open(os.devnull, "w") as sink:
            try:
                sys.stderr.flush()
            except Exception:
                pass
            os.dup2(sink.fileno(), stderr_fd)
            yield
    finally:
        try:
            sys.stderr.flush()
        except Exception:
            pass
        os.dup2(saved_fd, stderr_fd)
        os.close(saved_fd)

def merge_ocr_evidence(
    existing: list[EvidenceUnit],
    generated: list[EvidenceUnit],
) -> list[EvidenceUnit]:
    """
    Idempotent replacement.

    Native text/table/image evidence remains untouched. Previous OCR evidence is
    replaced so changing DPI/language/config does not accumulate duplicates.
    """
    preserved = [
        unit
        for unit
        in existing
        if unit.kind
        != "ocr_text_block"
    ]

    return (
        preserved
        + generated
    )


class OCREvidenceExtractor:
    def __init__(
        self,
        evidence_store: EvidenceStore | None = None,
    ):
        self.evidence_store = (
            evidence_store
            or EvidenceStore()
        )

    def extract(
        self,
        asset: SourceAsset,
        *,
        config: OCRConfig | None = None,
    ) -> tuple[
        list[EvidenceUnit],
        dict,
    ]:
        config = (
            config
            or OCRConfig()
        )

        status = doctor(
            config
        )

        if not status.ready:
            raise RuntimeError(
                "OCR is not ready: "
                + "; ".join(
                    status.warnings
                )
            )

        if not asset.stored_path:
            raise ValueError(
                f"Asset {asset.asset_id} "
                f"has no stored_path."
            )

        path = Path(
            asset.stored_path
        )

        if not path.exists():
            raise FileNotFoundError(
                path
            )

        language = "+".join(
            status.selected_languages
        )

        pdf = pymupdf.open(
            path
        )

        generated: list[
            EvidenceUnit
        ] = []

        page_stats = []

        try:
            for page_number, page in enumerate(
                pdf,
                start=1,
            ):
                # Full-page OCR is required for bulletins with broken native text.
                # Hide harmless native Tesseract diagnostics for 1-2 px table fragments.
                with _quiet_native_ocr_stderr():
                    textpage = (
                        page
                        .get_textpage_ocr(
                            language=language,
                            dpi=config.dpi,
                            full=config.full,
                            tessdata=(
                                status.tessdata
                            ),
                        )
                    )

                blocks = (
                    page.get_text(
                        "blocks",
                        textpage=textpage,
                        sort=True,
                    )
                    or []
                )

                page_units = 0
                page_chars = 0

                for block_index, block in enumerate(
                    blocks,
                    start=1,
                ):
                    if len(block) < 5:
                        continue

                    (
                        x0,
                        y0,
                        x1,
                        y1,
                        text,
                        *_
                    ) = block

                    # Do not persist tiny OCR fragments (usually table-rule noise).
                    block_width = max(0.0, float(x1) - float(x0))
                    block_height = max(0.0, float(y1) - float(y0))
                    if (
                        block_width < MIN_OCR_BLOCK_WIDTH
                        or block_height < MIN_OCR_BLOCK_HEIGHT
                    ):
                        continue

                    text = (
                        text
                        or ""
                    ).strip()

                    if not text:
                        continue

                    page_chars += len(
                        text
                    )

                    page_units += 1

                    generated.append(
                        EvidenceUnit(
                            asset_id=(
                                asset.asset_id
                            ),
                            kind=(
                                "ocr_text_block"
                            ),
                            content={
                                "text":
                                text,
                            },
                            text=text,
                            locator=(
                                SourceLocator(
                                    asset_id=(
                                        asset
                                        .asset_id
                                    ),
                                    page=(
                                        page_number
                                    ),
                                    bbox=[
                                        float(
                                            x0
                                        ),
                                        float(
                                            y0
                                        ),
                                        float(
                                            x1
                                        ),
                                        float(
                                            y1
                                        ),
                                    ],
                                )
                            ),
                            parser_name="ocr",
                            source_format=(
                                asset
                                .detected_format
                                .value
                            ),
                            extraction_confidence=0.82,
                            metadata={
                                "ocr_engine":
                                "tesseract",

                                "ocr_language":
                                language,

                                "ocr_dpi":
                                config.dpi,

                                "ocr_full":
                                config.full,

                                "block_index":
                                block_index,
                            },
                        )
                    )

                page_stats.append(
                    {
                        "page":
                        page_number,

                        "blocks":
                        page_units,

                        "chars":
                        page_chars,
                    }
                )
        finally:
            pdf.close()

        existing = (
            self.evidence_store
            .load(
                asset.asset_id
            )
        )

        merged = (
            merge_ocr_evidence(
                existing,
                generated,
            )
        )

        (
            evidence_path,
            manifest_path,
            manifest,
        ) = (
            self.evidence_store
            .save(
                asset.asset_id,
                merged,
            )
        )

        ocr_root = (
            self.evidence_store
            .root
            / asset.asset_id
            / "ocr"
        )

        ocr_root.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Store OCR text as a convenient derived artifact as well. Evidence JSONL
        # remains the canonical intermediate representation.
        by_page = {}

        for unit in generated:
            page_number = (
                unit.locator.page
                if unit.locator
                else None
            )

            by_page.setdefault(
                page_number,
                [],
            ).append(
                unit.text
                or ""
            )

        for page_number, texts in (
            by_page.items()
        ):
            if page_number is None:
                continue

            target = (
                ocr_root
                / (
                    f"page_"
                    f"{page_number:03d}"
                    f".txt"
                )
            )

            target.write_text(
                "\n\n".join(
                    texts
                ),
                encoding="utf-8",
            )

        ocr_manifest = {
            "asset_id":
            asset.asset_id,

            "engine":
            "tesseract",

            "languages":
            status.selected_languages,

            "dpi":
            config.dpi,

            "full":
            config.full,

            "tessdata":
            status.tessdata,

            "ocr_units":
            len(generated),

            "total_evidence_units":
            manifest.total_units,

            "page_stats":
            page_stats,

            "evidence_path":
            str(
                evidence_path
            ),

            "evidence_manifest_path":
            str(
                manifest_path
            ),
        }

        (
            ocr_root
            / "manifest.json"
        ).write_text(
            json.dumps(
                ocr_manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return (
            generated,
            ocr_manifest,
        )
