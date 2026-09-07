from types import SimpleNamespace

from src.dwh.energy_assets import (
    ENERGY_RELATION_PREDICATES,
    FACILITY_TYPES,
    SCHEMA_STATEMENTS,
    _region_context,
    _unit_facility_map,
)
from src.importers.datainfoparse_ids import stable_assertion_id


def test_assertion_id_is_stable():
    assert stable_assertion_id(
        "rel-1",
        "datainfoparse-gem-energy",
    ) == stable_assertion_id(
        "rel-1",
        "datainfoparse-gem-energy",
    )


def test_energy_schema_contains_map_and_topology_views():
    sql = "\n".join(SCHEMA_STATEMENTS)
    assert "dim_energy_facility" in sql
    assert "dim_energy_unit" in sql
    assert "bridge_energy_relation" in sql
    assert "vw_energy_map_points" in sql
    assert "vw_hydropower_topology" in sql


def test_hydropower_relations_are_supported():
    assert "hydropower_plant" in FACILITY_TYPES
    assert "LOCATED_ON" in ENERGY_RELATION_PREDICATES
    assert "USES_RESERVOIR" in ENERGY_RELATION_PREDICATES


def test_region_context_prefers_region_relation():
    entities = {
        "p": SimpleNamespace(
            entity_id="p",
            entity_type="hydropower_plant",
            canonical_name="Plant",
        ),
        "r": SimpleNamespace(
            entity_id="r",
            entity_type="region",
            canonical_name="Abay Region",
        ),
        "c": SimpleNamespace(
            entity_id="c",
            entity_type="country",
            canonical_name="Kazakhstan",
        ),
    }
    relations = [
        SimpleNamespace(
            predicate="LOCATED_IN",
            subject_entity_id="p",
            object_entity_id="c",
        ),
        SimpleNamespace(
            predicate="LOCATED_IN",
            subject_entity_id="p",
            object_entity_id="r",
        ),
    ]

    assert _region_context(
        entities,
        relations,
    ) == {"p": "Abay Region"}


def test_unit_facility_map_uses_part_of():
    entities = {
        "u": SimpleNamespace(
            entity_id="u",
            entity_type="energy_unit",
        ),
        "f": SimpleNamespace(
            entity_id="f",
            entity_type="hydropower_plant",
        ),
    }
    relations = [
        SimpleNamespace(
            predicate="PART_OF",
            subject_entity_id="u",
            object_entity_id="f",
        )
    ]

    assert _unit_facility_map(
        entities,
        relations,
    ) == {"u": "f"}
