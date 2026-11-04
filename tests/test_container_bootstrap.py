from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from backend.database.deployment_state import (
    SCHEMA_VERSION,
    deployment_readiness,
    optional_service_readiness,
    read_deployment_state,
    write_deployment_state,
)
from scripts.container_bootstrap import (
    BootstrapError,
    _national_hydropost_nquads,
    _publish_bundled_national_hydroposts,
    bootstrap,
    bootstrap_graph,
    seed_forecast_store,
    seed_runtime_store,
)


def _snapshot(root: Path, content: bytes = b"portable-dwh") -> Path:
    root.mkdir(parents=True)
    dump = root / "hydro_dwh.dump"
    dump.write_bytes(content)
    manifest = {
        "schema": "ai-energy-deployment-snapshot/v1",
        "snapshot_id": "kz-water-2026-10",
        "files": {
            dump.name: {
                "sha256": hashlib.sha256(content).hexdigest(),
                "bytes": len(content),
            }
        },
    }
    (root / "ai-energy-deployment-snapshot.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    return root


def _graph_snapshot(root: Path) -> Path:
    root = _snapshot(root)
    manifest_path = root / "ai-energy-deployment-snapshot.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    graph = root / "hydro_kg.nq"
    graph.write_bytes(b"<s> <p> <o> .\n")
    config = root / "repository-config.ttl"
    config.write_bytes(b"repository config")
    for path in (graph, config):
        manifest["files"][path.name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return root


def test_seed_forecast_store_copies_once_without_overwriting_runtime(tmp_path):
    snapshot = tmp_path / "snapshot"
    source = (
        snapshot / "runtime" / "AI-For-Energy-parser" / "storage" / "forecast"
        / "products" / "gfs" / "tile.tif"
    )
    source.parent.mkdir(parents=True)
    source.write_bytes(b"published-forecast")
    state_root = tmp_path / "state"

    first = seed_forecast_store(snapshot, state_root=state_root)
    seeded = state_root / "forecast" / "products" / "gfs" / "tile.tif"
    assert first == {"status": "SEEDED", "files": 1}
    assert seeded.read_bytes() == b"published-forecast"

    source.write_bytes(b"replacement-must-not-win")
    second = seed_forecast_store(snapshot, state_root=state_root)
    assert second == {"status": "PRESERVED_EXISTING", "files": 1}
    assert seeded.read_bytes() == b"published-forecast"


def test_runtime_seed_is_verified_resumable_and_preserves_existing_data(tmp_path):
    snapshot = _snapshot(tmp_path / "snapshot")
    contents = {
        "AI-For-Energy-parser/storage/bronze/objects/aa/example/original.json": ("parser/bronze/objects/aa/example/original.json", b"raw source"),
        "backend/data/processed/eo/scenes/scene.json": ("eo/scenes/scene.json", b"scene"),
        "data/derived_gis/water.geojson": ("derived_gis/water.geojson", b"mask"),
    }
    manifest_path = snapshot / "ai-energy-deployment-snapshot.json"
    manifest = json.loads(manifest_path.read_text())
    for relative, (_target, payload) in contents.items():
        source = snapshot / "runtime" / relative
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(payload)
        manifest["files"]["runtime/" + relative] = {
            "sha256": hashlib.sha256(payload).hexdigest(), "bytes": len(payload),
        }
    manifest_path.write_text(json.dumps(manifest))
    state = tmp_path / "state"
    first = seed_runtime_store(snapshot, state_root=state)
    assert first["copied"] == 3
    for target, payload in contents.values():
        assert (state / target).read_bytes() == payload
    (state / "eo/scenes/scene.json").write_bytes(b"new runtime version")
    (state / "derived_gis/water.geojson").unlink()
    resumed = seed_runtime_store(snapshot, state_root=state)
    assert resumed["copied"] == 1
    assert (state / "eo/scenes/scene.json").read_bytes() == b"new runtime version"
    assert (state / "derived_gis/water.geojson").read_bytes() == b"mask"
    (snapshot / "runtime/data/derived_gis/water.geojson").write_bytes(b"tampered")
    with pytest.raises(BootstrapError, match="snapshot.*mismatch"):
        seed_runtime_store(snapshot, state_root=tmp_path / "new-state")
    assert not (tmp_path / "new-state/derived_gis/water.geojson").exists()


def test_runtime_seed_requires_a_checksum_manifest(tmp_path):
    snapshot = tmp_path / "unverified-snapshot"
    source = snapshot / "runtime/backend/data/processed/eo/scenes/unverified.json"
    source.parent.mkdir(parents=True)
    source.write_text("{}")
    with pytest.raises(BootstrapError, match="runtime seed requires a verified snapshot manifest"):
        seed_runtime_store(snapshot, state_root=tmp_path / "state")
    assert not (tmp_path / "state/eo/scenes/unverified.json").exists()


def test_empty_start_initializes_schema_and_reports_degraded_without_snapshot(tmp_path):
    calls: list[str] = []
    report = bootstrap(
        snapshot_root=None,
        state_root=tmp_path,
        initialize=lambda: calls.append("init"),
        is_populated=lambda: False,
    )
    assert calls == ["init"]
    assert report.action == "initialized_empty"
    assert report.degraded is True
    state = read_deployment_state(tmp_path)
    assert state["status"] == "ready"
    assert state["schema_version"] == SCHEMA_VERSION
    assert deployment_readiness(tmp_path)["artifact_store"] is True


def test_snapshot_is_checksum_verified_and_second_run_is_noop(tmp_path):
    snapshot = _snapshot(tmp_path / "snapshot")
    calls: list[str] = []
    kwargs = dict(
        snapshot_root=snapshot,
        state_root=tmp_path / "state",
        initialize=lambda: calls.append("init"),
        restore_snapshot=lambda _path: calls.append("restore"),
        is_populated=lambda: False,
    )
    first = bootstrap(**kwargs)
    second = bootstrap(**kwargs)
    assert first.action == "restored_snapshot"
    assert second.action == "migrated_current"
    assert calls == ["restore", "init"]


def test_current_dwh_state_still_runs_idempotent_schema_migrations(tmp_path):
    state_root = tmp_path / "state"
    write_deployment_state(
        state_root,
        {"status": "ready", "schema_version": SCHEMA_VERSION, "snapshot_id": None},
    )
    calls: list[str] = []

    report = bootstrap(
        snapshot_root=None,
        state_root=state_root,
        initialize=lambda: calls.append("migrate"),
        is_populated=lambda: True,
    )

    assert calls == ["migrate"]
    assert report.action == "migrated_current"


def test_bundled_national_hydroposts_are_published_idempotently(tmp_path):
    publication = tmp_path / "national.geojson"
    publication.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")
    calls = []

    result = _publish_bundled_national_hydroposts(
        object(),
        publication_path=publication,
        importer=lambda path, config: calls.append((path, config)) or {"stations_upserted": 442},
    )

    assert result["stations_upserted"] == 442
    assert calls == [(publication, calls[0][1])]


def test_national_hydropost_publication_has_a_deterministic_knowledge_graph_projection(tmp_path):
    publication = tmp_path / "national.geojson"
    publication.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "id": "kazhydromet:station-1",
            "geometry": {"type": "Point", "coordinates": [71.4, 51.1]},
            "properties": {"name": "р. Есиль — г. Астана", "basin_id": "ISHIM"},
        }],
    }), encoding="utf-8")

    rendered = _national_hydropost_nquads(publication)

    assert "HydrologicalStation" in rendered
    assert "р. Есиль — г. Астана" in rendered
    assert "https://aiforenergy.kz/id/basin/ISHIM" in rendered
    assert "https://aiforenergy.kz/graph/source/kazhydromet-national" in rendered


def test_checksum_mismatch_stops_before_any_database_action(tmp_path):
    snapshot = _snapshot(tmp_path / "snapshot")
    (snapshot / "hydro_dwh.dump").write_bytes(b"portable-dwx")
    calls: list[str] = []
    with pytest.raises(BootstrapError, match="checksum"):
        bootstrap(
            snapshot_root=snapshot,
            state_root=tmp_path / "state",
            initialize=lambda: calls.append("init"),
            restore_snapshot=lambda _path: calls.append("restore"),
            is_populated=lambda: False,
        )
    assert calls == []


def test_dwh_bootstrap_verifies_only_restore_critical_artifacts(tmp_path):
    snapshot = _snapshot(tmp_path / "snapshot")
    manifest_path = snapshot / "ai-energy-deployment-snapshot.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    unrelated = snapshot / "runtime" / "large-derived-raster.tif"
    unrelated.parent.mkdir()
    unrelated.write_bytes(b"changed-after-bundle-verification")
    manifest["files"]["runtime/large-derived-raster.tif"] = {
        "sha256": hashlib.sha256(b"original").hexdigest(),
        "bytes": len(b"changed-after-bundle-verification"),
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    calls: list[str] = []

    report = bootstrap(
        snapshot_root=snapshot,
        state_root=tmp_path / "state",
        restore_snapshot=lambda _path: calls.append("restore"),
        is_populated=lambda: False,
    )

    assert report.action == "restored_snapshot"
    assert calls == ["restore"]


def test_populated_database_refuses_snapshot_mismatch_without_explicit_restore(tmp_path):
    snapshot = _snapshot(tmp_path / "snapshot")
    state_root = tmp_path / "state"
    write_deployment_state(
        state_root,
        {"status": "ready", "schema_version": SCHEMA_VERSION, "snapshot_id": "older"},
    )
    with pytest.raises(BootstrapError, match="--restore"):
        bootstrap(
            snapshot_root=snapshot,
            state_root=state_root,
            restore_snapshot=lambda _path: pytest.fail("must not restore"),
            is_populated=lambda: True,
        )


def test_explicit_restore_replaces_mismatched_snapshot_and_records_state(tmp_path):
    snapshot = _snapshot(tmp_path / "snapshot")
    state_root = tmp_path / "state"
    write_deployment_state(
        state_root,
        {"status": "ready", "schema_version": SCHEMA_VERSION, "snapshot_id": "older"},
    )
    calls: list[str] = []
    report = bootstrap(
        snapshot_root=snapshot,
        state_root=state_root,
        restore=True,
        restore_snapshot=lambda _path: calls.append("restore"),
        is_populated=lambda: True,
    )
    assert report.action == "restored_snapshot"
    assert calls == ["restore"]
    assert read_deployment_state(state_root)["snapshot_id"] == "kz-water-2026-10"


def test_interrupted_initialization_is_recovered_idempotently(tmp_path):
    state_root = tmp_path / "state"
    write_deployment_state(
        state_root,
        {"status": "initializing", "schema_version": SCHEMA_VERSION},
    )
    calls: list[str] = []
    report = bootstrap(
        snapshot_root=None,
        state_root=state_root,
        initialize=lambda: calls.append("init"),
        is_populated=lambda: True,
    )
    assert report.action == "migrated_existing"
    assert calls == ["init"]
    assert read_deployment_state(state_root)["status"] == "ready"


def test_stale_lock_from_crashed_container_is_recovered(tmp_path):
    state_root = tmp_path / "state"
    state_root.mkdir(parents=True)
    (state_root / ".bootstrap.lock").write_text(
        f"pid={__import__('os').getpid()}\n", encoding="utf-8"
    )
    calls: list[str] = []
    report = bootstrap(
        snapshot_root=None,
        state_root=state_root,
        initialize=lambda: calls.append("init"),
        is_populated=lambda: False,
    )
    assert report.action == "initialized_empty"
    assert calls == ["init"]
    assert not (state_root / ".bootstrap.lock").exists()


def test_readiness_requires_current_state_and_writable_artifact_directories(tmp_path):
    before = deployment_readiness(tmp_path)
    assert before["migrations"] is False
    write_deployment_state(
        tmp_path,
        {"status": "ready", "schema_version": SCHEMA_VERSION},
    )
    for name in ("artifacts", "forecast"):
        (tmp_path / name).mkdir(exist_ok=True)
    after = deployment_readiness(tmp_path)
    assert after == {"migrations": True, "artifact_store": True}


def test_optional_readiness_is_separate_and_never_leaks_service_urls(monkeypatch):
    monkeypatch.setenv("GRAPHDB_URL", "http://graphdb:7200")
    monkeypatch.setenv("QGIS_WMS_INTERNAL_URL", "http://qgis/qgis-server/")
    seen: list[str] = []

    def probe(url: str) -> bool:
        seen.append(url)
        return "graphdb" in url

    result = optional_service_readiness(probe)
    assert result == {"graphdb": True, "qgis": False}
    assert len(seen) == 2
    assert "http" not in json.dumps(result)


def test_graph_snapshot_requires_explicit_replace_and_records_its_own_version(tmp_path):
    snapshot = _graph_snapshot(tmp_path / "snapshot")
    state_root = tmp_path / "state"
    write_deployment_state(
        state_root, {"status": "ready", "schema_version": SCHEMA_VERSION}
    )
    with pytest.raises(BootstrapError, match="--restore"):
        bootstrap_graph(
            snapshot,
            state_root=state_root,
            is_populated=lambda: True,
            restore_graph=lambda *_args: pytest.fail("must not replace graph"),
        )
    calls: list[bool] = []
    report = bootstrap_graph(
        snapshot,
        state_root=state_root,
        restore=True,
        is_populated=lambda: True,
        restore_graph=lambda _path, replace: calls.append(replace),
    )
    assert report.action == "restored_graph_snapshot"
    assert calls == [True]
    assert read_deployment_state(state_root)["graph_snapshot_id"] == "kz-water-2026-10"


def test_graph_without_snapshot_initializes_empty_repository_as_degraded(tmp_path):
    calls: list[str] = []
    report = bootstrap_graph(
        None,
        state_root=tmp_path,
        initialize_graph=lambda: calls.append("init"),
        is_populated=lambda: False,
    )
    assert report.action == "initialized_empty_graph"
    assert report.degraded is True
    assert calls == ["init"]


def test_current_graph_state_reapplies_additive_national_projection(tmp_path):
    write_deployment_state(
        tmp_path,
        {"graph_status": "ready", "graph_snapshot_id": None},
    )
    calls: list[str] = []

    report = bootstrap_graph(
        None,
        state_root=tmp_path,
        initialize_graph=lambda: calls.append("publish"),
        is_populated=lambda: True,
    )

    assert report.action == "migrated_current"
    assert calls == ["publish"]
