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
from scripts.container_bootstrap import BootstrapError, bootstrap, bootstrap_graph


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
    assert second.action == "noop"
    assert calls == ["restore"]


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
