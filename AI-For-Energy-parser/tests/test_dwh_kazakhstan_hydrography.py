import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from src.dwh.hydrography import (
    load_hydrography_publication,
    prepare_hydrography_publication,
)


ROOT = Path(__file__).resolve().parents[1]


def publication(version="v1", *, source_asset_id="asset-hydrorivers-v1"):
    return {
        "publication_id": f"hydrorivers-kz-{version}",
        "source_asset_id": source_asset_id,
        "source_checksum": "a" * 64,
        "source_version": version,
        "review_status": "VALIDATED",
        "valid_from": "2026-10-20",
        "is_complete_snapshot": True,
        "basins": [
            {
                "type": "Feature",
                "properties": {
                    "basin_id": "IRTYSH",
                    "name": "Irtysh",
                    "aliases": ["Ertis"],
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[75, 48], [86, 48], [86, 53], [75, 53], [75, 48]]],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "basin_id": "ISHIM",
                    "name": "Ishim",
                    "aliases": ["Esil"],
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[66, 49], [75, 49], [75, 55], [66, 55], [66, 49]]],
                },
            },
        ],
        "reaches": [
            {
                "type": "Feature",
                "properties": {
                    "HYRIV_ID": 100,
                    "name": "Ақсу",
                    "basin_memberships": [{"basin_id": "IRTYSH", "overlap_ratio": 1.0}],
                    "canonical_entity_id": "ent_aqsu_irtysh",
                    "identity_evidence_type": "DIRECT",
                    "identity_evidence_method": "CURATED_SOURCE_ID",
                },
                "geometry": {"type": "LineString", "coordinates": [[80, 50], [81, 50]]},
            },
            {
                "type": "Feature",
                "properties": {
                    "HYRIV_ID": 200,
                    "name": "Ақсу",
                    "basin_memberships": [{"basin_id": "ISHIM", "overlap_ratio": 1.0}],
                },
                "geometry": {"type": "LineString", "coordinates": [[70, 51], [71, 51]]},
            },
        ],
        "edges": [
            {
                "upstream_source_feature_id": "100",
                "downstream_source_feature_id": "200",
                "relation": "FLOWS_INTO",
                "evidence_type": "DIRECT",
                "evidence_method": "SOURCE_NEXT_DOWN_ID",
            }
        ],
    }


class RecordingCursor:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=None):
        self.calls.append((sql, params))


class RecordingConnection:
    def __init__(self):
        self.cursor_instance = RecordingCursor()
        self.commits = 0
        self.rollbacks = 0

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_prepare_preserves_source_geometry_and_same_name_cross_basin_identity():
    prepared = prepare_hydrography_publication(publication())

    assert len(prepared.reference_features) == 2
    assert prepared.reference_features[0]["geometry"] == publication()["reaches"][0]["geometry"]
    assert prepared.reference_features[0]["reference_feature_id"] != prepared.reference_features[1]["reference_feature_id"]
    assert prepared.reference_features[0]["canonical_entity_id"] == "ent_aqsu_irtysh"
    assert prepared.reference_features[1]["canonical_entity_id"] is None
    assert prepared.reference_features[1]["identity_status"] == "UNRESOLVED"
    assert {row["basin_id"] for row in prepared.feature_basins} == {"IRTYSH", "ISHIM"}


def test_source_version_produces_new_reference_lineage_not_silent_rewrite():
    old = prepare_hydrography_publication(publication("v1", source_asset_id="hydrorivers"))
    new = prepare_hydrography_publication(publication("v2", source_asset_id="hydrorivers"))

    assert old.reference_features[0]["reference_feature_id"] != new.reference_features[0]["reference_feature_id"]
    assert old.reference_features[0]["source_feature_id"] == new.reference_features[0]["source_feature_id"]


def test_loader_is_transactional_and_second_load_has_identical_counts(monkeypatch):
    connections = []

    @contextmanager
    def fake_connect(_config):
        connection = RecordingConnection()
        connections.append(connection)
        yield connection

    monkeypatch.setattr("src.dwh.hydrography.connect", fake_connect)

    first = load_hydrography_publication(publication(), config=object())
    second = load_hydrography_publication(publication(), config=object())

    assert first == second == {
        "basins": 2,
        "reference_features": 2,
        "feature_basin_links": 2,
        "feature_entity_links": 1,
        "reach_edges": 1,
        "unresolved_features": 1,
    }
    assert [connection.commits for connection in connections] == [1, 1]
    assert all(connection.rollbacks == 0 for connection in connections)
    executed = "\n".join(call[0] for call in connections[0].cursor_instance.calls)
    assert "ON CONFLICT" in executed
    assert "dim_hydro_reference_feature" in executed


def test_proximity_only_identity_is_rejected():
    payload = publication()
    payload["reaches"][0]["properties"]["identity_evidence_method"] = "NEAREST_GEOMETRY"

    with pytest.raises(ValueError, match="proximity-only"):
        prepare_hydrography_publication(payload)


def test_additive_schema_and_views_retain_validated_active_publications():
    schema = (ROOT / "src" / "dwh" / "schema.py").read_text(encoding="utf-8")
    temporal = (ROOT / "src" / "dwh" / "temporal_views.py").read_text(encoding="utf-8")

    for table in (
        "dim_water_basin",
        "dim_hydro_reference_feature",
        "bridge_hydro_feature_basin",
        "bridge_hydro_feature_entity",
        "fact_hydro_reach_edge",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in schema
    assert "vw_kz_reference_hydrography" in temporal
    assert "vw_kz_hydro_entity_coverage" in temporal
    assert "publication_status = 'VALIDATED'" in temporal
    assert "DROP VIEW" not in temporal.upper()


def test_prepared_metadata_is_json_serializable_for_jsonb_storage():
    prepared = prepare_hydrography_publication(publication())
    json.dumps(prepared.reference_features, ensure_ascii=False)
