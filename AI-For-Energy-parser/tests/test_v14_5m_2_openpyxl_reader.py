from openpyxl import Workbook

from src.importers.datainfoparse import (
    read_dataaugust_kazakhstan,
)


HEADERS = [
    "Country/area",
    "Type",
    "Plant / Project name",
    "Subnational unit (state, province)",
    "River / Watercourse (hydropower only)",
    "City",
    "Latitude",
    "Longitude",
]


def _make_book(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Power facilities"
    ws.append(HEADERS)

    ws.append([
        "Kazakhstan",
        "hydropower",
        "Kapshagay HPP",
        "Almaty Region",
        "Ili River",
        "Qonaev",
        43.9,
        77.1,
    ])

    ws.append([
        "Kazakhstan",
        "oil/gas",
        "Bad Power Station",
        "Almaty Region",
        "",
        "",
        43.0,
        77.0,
    ])

    ws.append([
        "Kazakhstan",
        "hydropower",
        "Outside HPP",
        "East Kazakhstan Region",
        "Irtysh River",
        "",
        49.0,
        82.0,
    ])

    ws.append([
        "Kyrgyzstan",
        "hydropower",
        "Foreign HPP",
        "Jetisu Region",
        "River",
        "",
        42.0,
        75.0,
    ])

    wb.save(path)


def test_openpyxl_reader_filters_strict_scope(tmp_path):
    path = tmp_path / "DataAugust.xlsx"
    _make_book(path)

    rows = read_dataaugust_kazakhstan(
        path
    )

    assert len(rows) == 1
    assert (
        rows[0]["Plant / Project name"]
        == "Kapshagay HPP"
    )
    assert (
        rows[0][
            "River / Watercourse (hydropower only)"
        ]
        == "Ili River"
    )


def test_reader_preserves_coordinates_as_clean_strings(tmp_path):
    path = tmp_path / "DataAugust.xlsx"
    _make_book(path)

    row = read_dataaugust_kazakhstan(
        path
    )[0]

    assert row["Latitude"] == "43.9"
    assert row["Longitude"] == "77.1"
