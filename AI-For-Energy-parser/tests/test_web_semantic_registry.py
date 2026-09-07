from src.web_semantics.registry import (
    WebSemanticAdapterRegistry,
)


def test_web_semantic_adapters_registered():
    names = {
        adapter.name
        for adapter
        in WebSemanticAdapterRegistry()
        .all()
    }

    assert {
        "kegoc",
        "gem-hydropower",
        "iha-outlook-2025",
    } <= names
