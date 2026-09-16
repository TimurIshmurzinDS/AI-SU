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


def test_unique_multilingual_alias_reuses_entity_across_region_metadata(tmp_path: Path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    first, _ = registry.get_or_create(
        raw_name="Капшагайское водохранилище",
        entity_type="reservoir",
        region=None,
        asset_id="official",
        source_name="official",
        evidence_ids=[],
        aliases=["Kapchagay Reservoir"],
    )

    second, created = registry.get_or_create(
        raw_name="Kapshagayskoye Vodokhranilishche",
        entity_type="reservoir",
        region="Kazakhstan",
        asset_id="geonames:1519947",
        source_name="geonames-kazakhstan-hydro",
        evidence_ids=[],
        aliases=["Kapchagay Reservoir", "Капшагайское Водохранилище"],
    )

    assert created is False
    assert second.entity_id == first.entity_id
    assert second.canonical_name == "Капшагайское водохранилище"
    assert "Kapshagayskoye Vodokhranilishche" in second.aliases


def test_source_identity_reuses_reviewed_merge_on_future_import(tmp_path: Path):
    path = tmp_path / "entities.jsonl"
    registry = EntityRegistry(path)
    first, _ = registry.get_or_create(
        raw_name="Karatal River",
        entity_type="river",
        region="Jetisu Region",
        asset_id="geonames:1519928",
        source_name="reviewed-merge",
        evidence_ids=[],
    )
    registry.save()

    reloaded = EntityRegistry(path)
    second, created = reloaded.get_or_create(
        raw_name="Qaratal",
        entity_type="river",
        region="Kazakhstan",
        asset_id="geonames:1519928",
        source_name="geonames-kazakhstan-hydro",
        evidence_ids=[],
    )

    assert created is False
    assert second.entity_id == first.entity_id


def test_multilingual_lake_type_words_do_not_create_a_second_entity(tmp_path: Path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    first, _ = registry.get_or_create(
        raw_name="Lake Balkhash",
        entity_type="lake",
        region=None,
        asset_id="curated:lake-balkhash",
        source_name="curated",
        evidence_ids=[],
        aliases=["Балқаш"],
    )

    second, created = registry.get_or_create(
        raw_name="Ozero Balkhash",
        entity_type="lake",
        region="Kazakhstan",
        asset_id="geonames:12155677",
        source_name="geonames-kazakhstan-hydro",
        evidence_ids=[],
        aliases=["Балқаш Көлі", "Озеро Балхаш"],
    )

    assert created is False
    assert second.entity_id == first.entity_id
