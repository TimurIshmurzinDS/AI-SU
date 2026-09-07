from pathlib import Path

from src.canonical.entity_registry import EntityRegistry


def test_cleanup_preserves_entity_id_and_old_name_as_alias(
    tmp_path: Path,
):
    registry = EntityRegistry(
        tmp_path / "entities.jsonl"
    )

    entity, _ = registry.get_or_create(
        raw_name="Токташ өз.-Жауғаш-Батыр а.***",
        entity_type="hydrological_station",
        region="Zhambyl",
        asset_id="a1",
        source_name="kazhydromet",
        evidence_ids=["e1"],
    )

    old_id = entity.entity_id

    stats = registry.cleanup_existing(
        source_name="kazhydromet"
    )

    assert stats["changed_entities"] == 1

    updated = registry.entities[old_id]

    assert updated.entity_id == old_id
    assert (
        updated.canonical_name
        == "Токташ өз.-Жауғаш-Батыр а."
    )

    assert (
        "Токташ өз.-Жауғаш-Батыр а.***"
        in updated.aliases
    )

    resolved = registry.resolve_exact(
        raw_name="Токташ өз.-Жауғаш-Батыр а.",
        entity_type="hydrological_station",
        region="Zhambyl",
    )

    assert resolved is not None
    assert resolved.entity_id == old_id
