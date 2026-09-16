from __future__ import annotations

from backend import data_snapshot


def test_published_snapshot_is_versioned_and_measures_real_deltas(tmp_path, monkeypatch):
    monkeypatch.setattr(data_snapshot, "SNAPSHOT_PATH", tmp_path / "application_snapshot.json")
    before = {"raw_assets": 10, "eo_catalog": {"scenes": 2},
              "dwh": {"counts": {"fact_observation": 5}},
              "graphdb": {"semantic_triples": 8, "provenance_triples": 9},
              "gis": {"features": 3}}
    after = {"raw_assets": 11, "eo_catalog": {"scenes": 2},
             "dwh": {"counts": {"fact_observation": 6}},
             "graphdb": {"semantic_triples": 8, "provenance_triples": 9},
             "gis": {"features": 3}}
    first = data_snapshot.publish_snapshot(42, before, after)
    second = data_snapshot.publish_snapshot(43, after, after)
    assert first["deltas"]["raw_assets"] == 1
    assert first["deltas"]["dwh.fact_observation"] == 1
    assert first["deltas"]["eo_scenes"] == 0
    assert first["snapshot_id"] != second["snapshot_id"]
    assert data_snapshot.read_snapshot()["latest_ingestion_job_id"] == 43

