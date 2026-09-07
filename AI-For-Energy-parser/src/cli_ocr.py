from rich.console import Console
from rich.table import Table

from src.ocr.doctor import (
    doctor,
)
from src.ocr.models import (
    OCRConfig,
)
from src.ocr.service import (
    OCRService,
)


console = Console()


def run_doctor(
    languages: list[str],
):
    result = doctor(
        OCRConfig(
            languages=languages
        )
    )

    table = Table(
        title="OCR doctor"
    )

    table.add_column(
        "Property"
    )

    table.add_column(
        "Value"
    )

    values = {
        "ready":
        result.ready,

        "tessdata":
        result.tessdata,

        "requested":
        "+".join(
            result
            .requested_languages
        ),

        "selected":
        "+".join(
            result
            .selected_languages
        ),

        "missing":
        "+".join(
            result
            .missing_languages
        ),

        "warnings":
        "; ".join(
            result.warnings
        ),
    }

    for key, value in (
        values.items()
    ):
        table.add_row(
            str(key),
            str(value),
        )

    console.print(
        table
    )


def ocr_asset(
    asset_id: str,
    *,
    languages: list[str],
    dpi: int,
):
    (
        generated,
        manifest,
    ) = (
        OCRService()
        .process_asset(
            asset_id,
            languages=languages,
            dpi=dpi,
        )
    )

    table = Table(
        title="OCR result"
    )

    table.add_column(
        "Property"
    )
    table.add_column(
        "Value"
    )

    values = {
        "asset_id":
        asset_id,

        "ocr_units":
        len(generated),

        "languages":
        "+".join(
            manifest[
                "languages"
            ]
        ),

        "dpi":
        manifest[
            "dpi"
        ],

        "pages":
        len(
            manifest[
                "page_stats"
            ]
        ),

        "page_stats":
        manifest[
            "page_stats"
        ],
    }

    for key, value in (
        values.items()
    ):
        table.add_row(
            str(key),
            str(value),
        )

    console.print(
        table
    )


def ocr_source(
    source_name: str,
    *,
    languages: list[str],
    dpi: int,
):
    results = (
        OCRService()
        .process_source(
            source_name,
            languages=languages,
            dpi=dpi,
        )
    )

    table = Table(
        title="OCR source build"
    )

    for column in [
        "Status",
        "Region",
        "Date",
        "OCR units",
        "Pages",
        "Languages",
        "Asset",
        "Error",
    ]:
        table.add_column(
            column
        )

    for item in results:
        table.add_row(
            item["status"],
            item["region"],
            item["date"],
            str(
                item[
                    "ocr_units"
                ]
            ),
            str(
                item[
                    "pages"
                ]
            ),
            item[
                "languages"
            ],
            item[
                "asset_id"
            ],
            item[
                "error"
            ][:200],
        )

    console.print(
        table
    )
