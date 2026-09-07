from src.web_assets.ids import (
    stable_asset_id,
    stable_lineage_id,
)


def test_asset_id_is_deterministic():
    first = stable_asset_id(
        source_name="kegoc",
        child_url="https://example.org/a.pdf",
        sha256="abc",
    )

    second = stable_asset_id(
        source_name="kegoc",
        child_url="https://example.org/a.pdf",
        sha256="abc",
    )

    assert first == second


def test_lineage_id_is_deterministic():
    assert (
        stable_lineage_id(
            parent_url="https://example.org",
            child_asset_id="a1",
        )
        == stable_lineage_id(
            parent_url="https://example.org",
            child_asset_id="a1",
        )
    )
