import json

import pandas as pd

from src.storage.silver import SilverStore, make_parquet_safe


def test_mixed_object_column_becomes_string():
    df = pd.DataFrame({
        "Turbines": [
            4,
            "2 x 16.5 MW ; 1 x 18.5 MW",
            None,
            "3 x 22 MW",
        ],
        "Capacity (MW)": [227, 52, 100, 66],
    })

    safe, coercions = make_parquet_safe(df)

    assert str(safe["Turbines"].dtype) == "string"
    assert safe["Turbines"].iloc[0] == "4"
    assert safe["Turbines"].iloc[1] == "2 x 16.5 MW ; 1 x 18.5 MW"
    assert coercions["Turbines"]["action"] == "mixed_object_to_string"

    assert pd.api.types.is_integer_dtype(safe["Capacity (MW)"])


def test_nested_object_is_json_stringified():
    df = pd.DataFrame({
        "metadata": [
            {"a": 1},
            {"b": 2},
        ]
    })

    safe, coercions = make_parquet_safe(df)

    assert str(safe["metadata"].dtype) == "string"
    assert json.loads(safe["metadata"].iloc[0]) == {"a": 1}
    assert coercions["metadata"]["action"] == "mixed_object_to_string"


def test_silver_store_writes_mixed_dataframe(tmp_path):
    df = pd.DataFrame({
        "Turbines": [4, "2 x 16.5 MW ; 1 x 18.5 MW"],
        "Capacity (MW)": [227, 52],
    })

    store = SilverStore(root=tmp_path)

    outputs = store.save(
        df,
        asset_id="asset_test",
        source_filename="Hydropower.xlsx",
        config={},
        stats={},
        output_name="test_hydro",
    )

    assert outputs["parquet"].exists()
    assert outputs["jsonl"].exists()
    assert outputs["csv"].exists()
    assert outputs["manifest"].exists()

    loaded = pd.read_parquet(outputs["parquet"])

    assert loaded["Turbines"].tolist() == [
        "4",
        "2 x 16.5 MW ; 1 x 18.5 MW",
    ]

    manifest = json.loads(
        outputs["manifest"].read_text(encoding="utf-8")
    )

    assert (
        manifest["storage_coercions"]["Turbines"]["action"]
        == "mixed_object_to_string"
    )
