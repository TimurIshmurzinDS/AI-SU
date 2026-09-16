import pytest

from src.sources.connectors import data_egov_water as source


def test_numeric_fields_reject_non_numbers_without_inventing_units():
    assert source._number("187882.18999999997") == "187882.18999999997"
    assert source._number("0") == "0"
    with pytest.raises(ValueError, match="NON_NUMERIC"):
        source._number("unknown m3")


def test_normalization_keeps_missing_unit_and_period_and_raw_locator(tmp_path, monkeypatch):
    meta = {"apiUri": source.DATASET_ID,
            "fields": {key: {"type": "string"} for key in source.METRICS}}
    rows = {"elements": [{"id": "1", "typeofuseru": "Хозяйственно-питьевые",
                          "waterintakeru": "10.25", "wateruseru": "8.5",
                          "drainageru": "1.75"}]}
    monkeypatch.setattr(source, "_verified_raw", lambda asset: (meta, "meta-sha")
                        if asset == "meta" else (rows, "row-sha"))
    result = source.normalize_dataset({"metadata_asset_id": "meta",
                                       "row_asset_ids": ["page-1"],
                                       "expected_rows": 1}, output_root=tmp_path)
    import json
    record = json.loads((tmp_path / f"{source.DATASET_ID}_{source.VERSION}.json")
                        .read_text(encoding="utf-8"))["records"][0]
    assert result["metric_count"] == 3
    assert record["unit"] is None and record["observation_date"] is None
    assert record["source_asset_id"] == "page-1"
    assert record["source_json_path"] == "/elements/0"
    assert record["values"]["water_withdrawal_reported"] == "10.25"
