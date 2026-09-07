from pathlib import Path

from src.web_pipeline.global_entities import (
    GlobalEntityRegistryBridge,
)


def write_registry(
    path: Path,
):
    path.write_text(
        (
            '{"entity_id":"entity-existing","entity_type":"region",'
            '"canonical_name":"Europe","aliases":["Европа"],"metadata":{}}\n'
        ),
        encoding="utf-8",
    )


def test_existing_global_entity_id_is_reused(
    tmp_path,
):
    path = (
        tmp_path
        / "entities.jsonl"
    )

    write_registry(
        path
    )

    registry = (
        GlobalEntityRegistryBridge(
            path
        )
    )

    result = (
        registry.preview_resolution(
            entity_type="region",
            name="Europe",
        )
    )

    assert (
        result.status
        == "REUSED"
    )

    assert (
        result.entity_id
        == "entity-existing"
    )


def test_known_alias_reuses_same_entity(
    tmp_path,
):
    path = (
        tmp_path
        / "entities.jsonl"
    )

    write_registry(
        path
    )

    registry = (
        GlobalEntityRegistryBridge(
            path
        )
    )

    result = (
        registry.preview_resolution(
            entity_type="region",
            name="Европа",
        )
    )

    assert (
        result.status
        == "REUSED"
    )

    assert (
        result.entity_id
        == "entity-existing"
    )

    assert (
        result.matched_by
        == "alias"
    )


def test_no_fuzzy_merge(
    tmp_path,
):
    path = (
        tmp_path
        / "entities.jsonl"
    )

    write_registry(
        path
    )

    registry = (
        GlobalEntityRegistryBridge(
            path
        )
    )

    result = (
        registry.preview_resolution(
            entity_type="region",
            name="Europ",
        )
    )

    assert (
        result.status
        == "WOULD_CREATE"
    )
