from src.web_assets.state import (
    WebAssetStateStore,
)


def test_state_roundtrip(tmp_path):
    store = WebAssetStateStore(
        tmp_path
        / "state.json"
    )

    state = {
        "by_url":
        {
            "https://example.org/a.pdf":
            "a1",
        },

        "by_sha256":
        {
            "abc":
            "a1",
        },

        "assets":
        {
            "a1":
            {
                "asset_id":
                "a1",
            }
        },

        "lineage":
        {},
    }

    store.save(
        state
    )

    assert (
        store.load()
        == state
    )
