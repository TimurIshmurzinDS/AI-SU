from src.domain.kazhydromet.extractor import (
    _best_tables,
)
from src.extraction.models import (
    ExtractedTable,
    ExtractedValue,
    SourceLocator,
)


def make_table(
    page: int,
    rows: int,
):
    return ExtractedTable(
        table_id=f"p{page}",
        columns=[
            "station",
            "critical",
            "level",
            "change",
            "flow",
            "state",
        ],
        rows=[
            [
                ExtractedValue(
                    raw_value=(
                        f"station {i}"
                    )
                ),
                ExtractedValue(
                    raw_value=500 + i
                ),
                ExtractedValue(
                    raw_value=200 + i
                ),
                ExtractedValue(
                    raw_value=0
                ),
                ExtractedValue(
                    raw_value=10 + i
                ),
                ExtractedValue(
                    raw_value="-"
                ),
            ]
            for i
            in range(rows)
        ],
        locator=SourceLocator(
            asset_id="a",
            page=page,
        ),
    )


def test_best_tables_keeps_one_bilingual_page():
    page1 = make_table(
        1,
        20,
    )

    page2 = make_table(
        2,
        20,
    )

    selected = (
        _best_tables(
            [
                page1,
                page2,
            ]
        )
    )

    assert len(
        selected
    ) == 1
