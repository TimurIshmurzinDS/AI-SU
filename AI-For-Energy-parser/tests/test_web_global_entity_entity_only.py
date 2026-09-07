from src.web_pipeline.global_entities import (
    GlobalEntityRegistryBridge,
    WebGlobalEntityResolver,
)
from src.web_semantics.models import (
    WebSemanticEntity,
    WebSemanticPreview,
)


def test_entity_only_candidate_is_resolved(
    tmp_path,
):
    registry = (
        GlobalEntityRegistryBridge(
            tmp_path
            / "entities.jsonl"
        )
    )

    resolver = (
        WebGlobalEntityResolver(
            registry
        )
    )

    preview = WebSemanticPreview(
        source_name="kegoc",
        source_url="https://example.org",
        entities=[
            WebSemanticEntity(
                entity_type="hydropower_plant",
                canonical_name="Шульбинская ГЭС",
                confidence=0.99,
            )
        ],
        facts=[],
    )

    result = (
        resolver.resolve_preview(
            preview
        )
    )

    assert (
        len(
            result
        )
        == 1
    )

    assert (
        result[
            0
        ].requested_name
        == "Шульбинская ГЭС"
    )
