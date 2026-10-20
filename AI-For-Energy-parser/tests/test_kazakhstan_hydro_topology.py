import pytest

from src.graph import vocab
from src.graph.hydro_topology_projection import project_hydro_topology
from src.graph.ontology_schema import (
    OWL_INVERSE_OF,
    RDFS_DOMAIN,
    RDFS_RANGE,
    ontology_triples,
)


class MemoryStore:
    def __init__(self):
        self.semantic = set()
        self.provenance = set()

    def save(self, *, semantic_triples, provenance_triples):
        self.semantic.update(semantic_triples)
        self.provenance.update(provenance_triples)


def sample_rows():
    common = {
        "source_asset_id": "asset-hydrorivers-v10",
        "source_checksum": "a" * 64,
        "source_version": "v1.0",
        "valid_from": "2026-10-20",
        "valid_to": None,
    }
    return [
        {
            **common,
            "row_type": "REFERENCE_FEATURE",
            "reference_feature_id": "reach-100",
            "source_feature_id": "100",
            "feature_type": "RIVER_REACH",
            "feature_name": "Ertis reach 100",
            "basin_ids": ["IRTYSH"],
        },
        {
            **common,
            "row_type": "REFERENCE_FEATURE",
            "reference_feature_id": "reach-200",
            "source_feature_id": "200",
            "feature_type": "RIVER_REACH",
            "feature_name": "Ertis reach 200",
            "basin_ids": ["IRTYSH"],
        },
        {
            **common,
            "row_type": "REACH_EDGE",
            "upstream_reference_feature_id": "reach-100",
            "downstream_reference_feature_id": "reach-200",
            "relation": "FLOWS_INTO",
            "evidence_type": "DIRECT",
            "evidence_method": "SOURCE_NEXT_DOWN_ID",
        },
    ]


def test_ontology_declares_national_hydro_classes_domains_ranges_and_inverses():
    triples = ontology_triples()

    for class_iri in (
        vocab.WATER_MANAGEMENT_BASIN,
        vocab.RIVER_REACH,
        vocab.CATCHMENT,
    ):
        assert any(f"<{class_iri}>" in line and "Class" in line for line in triples)
    assert any(
        f"<{vocab.WITHIN_BASIN}>" in line
        and f"<{RDFS_DOMAIN}>" in line
        and "HydrologicalFeature" in line
        for line in triples
    )
    assert any(
        f"<{vocab.WITHIN_BASIN}>" in line
        and f"<{RDFS_RANGE}>" in line
        and "WaterManagementBasin" in line
        for line in triples
    )
    assert any(
        f"<{vocab.UPSTREAM_OF}>" in line
        and f"<{OWL_INVERSE_OF}>" in line
        and f"<{vocab.DOWNSTREAM_OF}>" in line
        for line in triples
    )


def test_projection_keeps_direct_topology_and_computed_basin_evidence_distinct():
    store = MemoryStore()

    result = project_hydro_topology(sample_rows(), store=store)

    assert result["reference_features"] == 2
    assert result["topology_relations"] == 1
    assert result["basin_relations"] == 2
    assert any(vocab.RIVER_REACH in line and "reach-100" in line for line in store.semantic)
    assert any(vocab.WITHIN_BASIN in line and "IRTYSH" in line for line in store.semantic)
    assert any(vocab.UPSTREAM_OF in line and "reach-100" in line and "reach-200" in line for line in store.semantic)
    assert any(vocab.DOWNSTREAM_OF in line and "reach-100" in line and "reach-200" in line for line in store.semantic)
    assert any(vocab.EVIDENCE_TYPE in line and '"DIRECT"' in line for line in store.provenance)
    assert any(vocab.EVIDENCE_TYPE in line and '"COMPUTED"' in line for line in store.provenance)
    assert any(vocab.VALID_FROM in line and "2026-10-20" in line for line in store.provenance)
    assert any(vocab.SOURCE_CHECKSUM in line and "aaaaaaaa" in line for line in store.provenance)


def test_projection_is_idempotent_for_set_backed_store():
    store = MemoryStore()
    first = project_hydro_topology(sample_rows(), store=store)
    semantic_count = len(store.semantic)
    provenance_count = len(store.provenance)
    second = project_hydro_topology(sample_rows(), store=store)

    assert first == second
    assert len(store.semantic) == semantic_count
    assert len(store.provenance) == provenance_count


def test_projection_rejects_proximity_only_identity_and_topology():
    rows = sample_rows()
    rows.append(
        {
            "row_type": "ENTITY_RELATION",
            "reference_feature_id": "reach-100",
            "entity_id": "river-ertis",
            "relation": "SPATIAL_REPRESENTATION_OF",
            "evidence_type": "COMPUTED",
            "evidence_method": "NEAREST_GEOMETRY",
            "source_asset_id": "asset-hydrorivers-v10",
            "source_checksum": "a" * 64,
            "source_version": "v1.0",
        }
    )

    with pytest.raises(ValueError, match="proximity-only"):
        project_hydro_topology(rows, store=MemoryStore())


def test_monitor_inflow_and_outflow_relations_use_declared_predicates():
    store = MemoryStore()
    rows = sample_rows() + [
        {
            "row_type": "ENTITY_RELATION",
            "subject_id": "station-1",
            "object_id": "reach-100",
            "relation": "MONITORS",
            "evidence_type": "DIRECT",
            "evidence_method": "CURATED_STATION_REGISTER",
            "source_asset_id": "asset-stations",
            "source_checksum": "b" * 64,
            "source_version": "2026-10",
        },
        {
            "row_type": "ENTITY_RELATION",
            "subject_id": "reach-200",
            "object_id": "reservoir-1",
            "relation": "INFLOW_TO",
            "evidence_type": "DIRECT",
            "evidence_method": "CURATED_HYDROLOGY",
            "source_asset_id": "asset-water-links",
            "source_checksum": "c" * 64,
            "source_version": "2026-10",
        },
        {
            "row_type": "ENTITY_RELATION",
            "subject_id": "reservoir-1",
            "object_id": "reach-300",
            "relation": "OUTFLOW_FROM",
            "evidence_type": "DIRECT",
            "evidence_method": "CURATED_HYDROLOGY",
            "source_asset_id": "asset-water-links",
            "source_checksum": "c" * 64,
            "source_version": "2026-10",
        },
    ]

    result = project_hydro_topology(rows, store=store)

    assert result["entity_relations"] == 3
    assert any(vocab.MONITORS in line for line in store.semantic)
    assert any(vocab.INFLOW_TO in line for line in store.semantic)
    assert any(vocab.OUTFLOW_FROM in line for line in store.semantic)
