from types import SimpleNamespace

from src.dwh.loader import _dwh_only_entity_for_fact


def test_missing_app_entity_is_preserved_as_dwh_only_dimension():
    fact = SimpleNamespace(
        entity_id="ent_foreign_history",
        entity_type="hydrological_station",
        region="unknown",
        metadata={"source_entity_raw": "Toktogul (Kyrgyzstan)"},
    )
    entity = _dwh_only_entity_for_fact(fact)
    assert entity.entity_id == fact.entity_id
    assert entity.canonical_name == "Toktogul (Kyrgyzstan)"
    assert entity.region is None
    assert entity.metadata["dwh_only"] is True
    assert entity.metadata["human_graph_hidden"] is True
