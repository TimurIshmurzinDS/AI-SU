from pathlib import Path

from src.canonical.entity_registry import EntityRegistry


def test_exact_normalized_name_reuses_entity(tmp_path: Path):
    registry = EntityRegistry(
        tmp_path / "entities.jsonl"
    )

    first, created_first = registry.get_or_create(
        raw_name="Талас өз. — Жасөркен а.",
        entity_type="hydrological_station",
        region="Zhambyl",
        asset_id="a1",
        source_name="source1",
        evidence_ids=["e1"],
    )

    second, created_second = registry.get_or_create(
        raw_name="Талас өз. - Жасөркен а.",
        entity_type="hydrological_station",
        region="Zhambyl",
        asset_id="a2",
        source_name="source2",
        evidence_ids=["e2"],
    )

    assert created_first is True
    assert created_second is False
    assert first.entity_id == second.entity_id
    assert len(second.source_refs) == 2


def test_same_name_different_region_is_not_auto_merged(tmp_path: Path):
    registry = EntityRegistry(
        tmp_path / "entities.jsonl"
    )

    first, _ = registry.get_or_create(
        raw_name="Station A",
        entity_type="hydrological_station",
        region="Zhambyl",
        asset_id="a1",
        source_name="source",
        evidence_ids=[],
    )

    second, _ = registry.get_or_create(
        raw_name="Station A",
        entity_type="hydrological_station",
        region="Almaty",
        asset_id="a2",
        source_name="source",
        evidence_ids=[],
    )

    assert first.entity_id != second.entity_id
