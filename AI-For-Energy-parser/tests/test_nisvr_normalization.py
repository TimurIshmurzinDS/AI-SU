from src.sources.connectors.nisvr import normalize_nisvr_row, parse_coordinate


def test_nisvr_dms_point_stays_point_and_missing_stays_missing():
    item = normalize_nisvr_row(
        {"Название": "Бестюбинское водохранилище", "Тип объекта": "Водохранилище",
         "Долгота": "78° 54' 8.88\" E", "Широта": "43° 1' 42.56\" N",
         "Статус": ""}, asset_id="asset_1", row_number=7,
    )
    assert item["canonical_type_candidate"] == "reservoir"
    assert item["geometry_type"] == "Point"
    assert "polygon" not in item and "status" not in item
    assert item["source_locator"] == {"row": 7}
    assert abs(item["longitude"] - 78.9024667) < 0.00001


def test_nisvr_rejects_invalid_coordinates_without_zero_filling():
    item = normalize_nisvr_row(
        {"Широта": "999", "Долгота": "not a coordinate"},
        asset_id="asset_2", row_number=2,
    )
    assert "latitude" not in item and "longitude" not in item
    assert item["warnings"] == ["INVALID_LATITUDE", "INVALID_LONGITUDE"]
    assert parse_coordinate("91", axis="latitude") is None
