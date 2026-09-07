from src.web_assets.source_adapters.registry import (
    resolve_source_adapter,
)


def test_source_adapter_resolution_v13_8b():
    assert (
        resolve_source_adapter(
            "gem-hydropower"
        ).name
        == "gem_hydropower_v13_8b"
    )

    assert (
        resolve_source_adapter(
            "iha-outlook-2025"
        ).name
        == "iha_outlook_v13_8b"
    )

    assert (
        resolve_source_adapter(
            "kegoc"
        )
        is None
    )
