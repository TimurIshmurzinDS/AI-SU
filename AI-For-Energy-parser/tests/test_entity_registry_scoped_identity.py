from src.canonical.entity_registry import EntityRegistry


def test_reviewed_identity_prefers_unique_explicit_in_scope_target(tmp_path):
    registry = EntityRegistry(path=tmp_path / "entities.jsonl")
    scoped, _ = registry.get_or_create(
        raw_name="Canonical Reservoir",
        entity_type="reservoir",
        region=None,
        asset_id="curated:reservoir",
        source_name="curated",
        evidence_ids=["curated:1"],
        metadata_updates={"scope_status": "IN_SCOPE"},
    )
    duplicate, _ = registry.get_or_create(
        raw_name="Canonical Reservoir",
        entity_type="reservoir",
        region="unknown",
        asset_id="asset_old",
        source_name="legacy",
        evidence_ids=["legacy:1"],
    )
    assert duplicate.entity_id != scoped.entity_id

    resolved, created = registry.get_or_create(
        raw_name="Reviewed Source Label",
        identity_name="Canonical Reservoir",
        entity_type="reservoir",
        region="unknown",
        asset_id="asset_new",
        source_name="kazhydromet",
        evidence_ids=["new:1"],
    )

    assert created is False
    assert resolved.entity_id == scoped.entity_id
