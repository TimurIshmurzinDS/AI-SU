from src.domain.kazhydromet.extractor import (
    is_hydrology_table,
    is_reservoir_table,
)
from src.extraction.models import (
    ExtractedTable,
    ExtractedValue,
)


def row(values):
    return [
        ExtractedValue(
            raw_value=value
        )
        for value
        in values
    ]


def test_structural_hydrology_detection_with_corrupt_headers():
    table = ExtractedTable(
        columns=[
            "Ha:gaHHe",
            "KpuurveocuI",
            "YpoeeHu",
            "Hsnresenue",
            "PacxoA",
            "Cocroquue",
        ],
        rows=[
            row(
                [
                    f"station {i}",
                    500 + i,
                    200 + i,
                    0,
                    10 + i,
                    "-",
                ]
            )
            for i
            in range(12)
        ],
    )

    assert (
        is_hydrology_table(
            table
        )
        is True
    )


def test_structural_reservoir_detection_with_corrupt_headers():
    table = ExtractedTable(
        columns=[
            "Ha3saHHe",
            "normal1",
            "normal2",
            "actual1",
            "actual2",
            "flow1",
            "flow2",
        ],
        rows=[
            row(
                [
                    "Reservoir A",
                    519.0,
                    620.0,
                    512.56,
                    247.9,
                    9.4,
                    28.0,
                ]
            ),
            row(
                [
                    "Reservoir B",
                    886.5,
                    550.0,
                    880.0,
                    300.0,
                    7.1,
                    26.0,
                ]
            ),
        ],
    )

    assert (
        is_reservoir_table(
            table
        )
        is True
    )
