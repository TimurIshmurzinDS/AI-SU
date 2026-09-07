from src.web_pipeline.global_entities import (
    GlobalEntityRegistryBridge,
)


def test_apply_is_idempotent(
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

    first = (
        registry.apply_resolution(
            entity_type="dataset",
            name="Global Hydropower Tracker",
            aliases=[],
            source_name="gem-hydropower",
            source_url="https://example.org",
        )
    )

    second = (
        registry.apply_resolution(
            entity_type="dataset",
            name="Global Hydropower Tracker",
            aliases=[],
            source_name="gem-hydropower",
            source_url="https://example.org",
        )
    )

    assert (
        first.entity_id
        == second.entity_id
    )

    assert (
        first.status
        == "CREATED"
    )

    assert (
        second.status
        == "REUSED"
    )

    lines = [
        line
        for line
        in path.read_text(
            encoding="utf-8",
        ).splitlines()
        if line.strip()
    ]

    assert (
        len(
            lines
        )
        == 1
    )
