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


def test_collect_counts_exposes_dwh_view_inventory_and_hpp_analytics(monkeypatch):
    monkeypatch.setattr(data_snapshot, "dwh_snapshot", lambda: {
        "status": "ok",
        "tables": 24,
        "views": 25,
        "table_names": ["fact_observation"],
        "view_names": ["vw_hpp_hydrology_daily", "vw_other"],
        "counts": {"fact_observation": 73860},
        "view_counts": {
            "vw_hpp_hydrology_daily": 10354,
            "vw_other": 1,
        },
    })
    monkeypatch.setattr(data_snapshot, "graph_snapshot", lambda: {
        "status": "ok", "semantic_triples": 1, "provenance_triples": 2,
        "application_knowledge_triples": 3,
        "knowledge_triples_total": 3,
        "hydro_reference_triples": 5,
        "named_graph_counts": {"semantic": 1, "provenance": 2, "reference": 5},
        "total_named_graph_triples": 8,
    })
    monkeypatch.setattr(data_snapshot, "_manifest_count", lambda: 3)
    monkeypatch.setattr(data_snapshot, "_normalized_count", lambda: 4)
    monkeypatch.setattr(data_snapshot, "_eo_count", lambda: 5)

    stores = data_snapshot.collect_counts(include_map=False)

    assert stores["dwh"]["tables"] == 24
    assert stores["dwh"]["views"] == 25
    assert stores["dwh"]["view_names"] == [
        "vw_hpp_hydrology_daily", "vw_other"
    ]
    assert stores["dwh"]["hpp_hydrology_analytical_views"] == {
        "vw_hpp_hydrology_daily": 10354
    }
    assert stores["graphdb"]["application_knowledge_triples"] == 3
    assert stores["graphdb"]["hydro_reference_triples"] == 5
    assert stores["graphdb"]["total_named_graph_triples"] == 8
