from src.web_pipeline.global_entities import (
    GlobalEntityRegistryBridge,
    WebGlobalEntityResolver,
)
from src.web_semantics.models import (
    WebSemanticEntity,
    WebSemanticPreview,
)


def test_same_exact_subject_from_two_sources_reuses_global_id(
    tmp_path,
):
    path = (
        tmp_path
        / "entities.jsonl"
    )

    registry = (
        GlobalEntityRegistryBridge(
            path
        )
    )

    resolver = (
        WebGlobalEntityResolver(
            registry
        )
    )

    gem = WebSemanticPreview(
        source_name="gem-hydropower",
        source_url="https://gem.example",
        entities=[
            WebSemanticEntity(
                entity_type="global_hydropower_sector",
                canonical_name="Global hydropower sector",
                confidence=0.99,
            )
        ],
    )

    iha = WebSemanticPreview(
        source_name="iha-outlook-2025",
        source_url="https://iha.example",
        entities=[
            WebSemanticEntity(
                entity_type="global_hydropower_sector",
                canonical_name="Global hydropower sector",
                confidence=0.99,
            )
        ],
    )

    first = (
        resolver.resolve_apply(
            gem
        )[
            0
        ]
    )

    second = (
        resolver.resolve_apply(
            iha
        )[
            0
        ]
    )

    assert (
        first.entity_id
        == second.entity_id
    )

    assert (
        second.status
        == "REUSED"
    )
