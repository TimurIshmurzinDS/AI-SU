from src.canonical.entity_registry import EntityRegistry
from src.canonical.models import CanonicalEntity


def test_bulletin_station_name_resolves_to_unique_registry_post(tmp_path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    station = CanonicalEntity(
        entity_id="ent_registry_ile_ushzharma",
        entity_type="hydrological_station",
        canonical_name="Иле - с. Ушжарма",
        normalized_name="иле - с. ушжарма",
        region=None,
        metadata={"post_code": 14001, "basin": "BALHASH-ALAKOL"},
    )
    registry.entities[station.entity_id] = station
    registry._rebuild_lookup()

    matched = registry.resolve_exact(
        raw_name="р.Иле-с.Ушжарма",
        entity_type="hydrological_station",
        region="Almaty",
    )

    assert matched is not None
    assert matched.entity_id == station.entity_id


def test_station_fallback_refuses_ambiguous_registry_signature(tmp_path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    for suffix in ("a", "b"):
        station = CanonicalEntity(
            entity_id=f"ent_{suffix}",
            entity_type="hydrological_station",
            canonical_name="Иле - с. Ушжарма",
            normalized_name="иле - с. ушжарма",
            region=None,
            metadata={"post_code": 14001 if suffix == "a" else 14002},
        )
        registry.entities[station.entity_id] = station
    registry._rebuild_lookup()

    assert registry.resolve_exact(
        raw_name="р.Иле-с.Ушжарма",
        entity_type="hydrological_station",
        region="Almaty",
    ) is None


def test_kazhydromet_alias_does_not_replace_authoritative_registry_name(tmp_path):
    registry = EntityRegistry(tmp_path / "entities.jsonl")
    station = CanonicalEntity(
        entity_id="ent_registry",
        entity_type="hydrological_station",
        canonical_name="Иле - с. Ушжарма",
        normalized_name="иле - с. ушжарма",
        metadata={"post_code": 14001},
    )
    registry.entities[station.entity_id] = station
    registry._rebuild_lookup()

    resolved, created = registry.get_or_create(
        raw_name="р.Иле-с.Ушжарма",
        entity_type="hydrological_station",
        region="Almaty",
        asset_id="asset_daily",
        source_name="kazhydromet",
        evidence_ids=["ev_1"],
    )

    assert created is False
    assert resolved.canonical_name == "Иле - с. Ушжарма"
    assert "р.Иле-с.Ушжарма" in resolved.aliases
