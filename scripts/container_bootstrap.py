"""Idempotently initialize or explicitly restore the container DWH.

The pure ``bootstrap`` function accepts injected database actions so its safety
contract can be verified without a running PostgreSQL server.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from backend.database.deployment_state import (
    SCHEMA_VERSION,
    ensure_artifact_directories,
    read_deployment_state,
    write_deployment_state,
)


MANIFEST_NAME = "ai-energy-deployment-snapshot.json"


class BootstrapError(RuntimeError):
    pass


@dataclass(frozen=True)
class BootstrapReport:
    action: str
    schema_version: str
    snapshot_id: str | None
    degraded: bool
    message: str


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verified_snapshot(
    snapshot_root: str | Path | None,
    *,
    required_files: set[str] | None = None,
) -> tuple[Path, dict] | None:
    if not snapshot_root:
        return None
    root = Path(snapshot_root).resolve()
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BootstrapError(f"invalid snapshot manifest: {exc}") from exc
    if manifest.get("schema") != "ai-energy-deployment-snapshot/v1":
        raise BootstrapError("unsupported snapshot manifest schema")
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise BootstrapError("snapshot manifest contains no files")
    selected_names = set(files) if required_files is None else required_files
    missing_manifest_entries = selected_names - set(files)
    if missing_manifest_entries:
        missing = ", ".join(sorted(missing_manifest_entries))
        raise BootstrapError(f"snapshot manifest is missing required files: {missing}")
    for name in sorted(selected_names):
        expected = files[name]
        candidate = (root / name).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise BootstrapError(f"snapshot path escapes root: {name}") from exc
        if not candidate.is_file():
            raise BootstrapError(f"snapshot file is missing: {name}")
        actual_size = candidate.stat().st_size
        if actual_size != int(expected.get("bytes", -1)):
            raise BootstrapError(f"snapshot size mismatch: {name}")
        if _sha256(candidate) != str(expected.get("sha256", "")).lower():
            raise BootstrapError(f"snapshot checksum mismatch: {name}")
    manifest_hash = _sha256(manifest_path)
    manifest["snapshot_id"] = str(
        manifest.get("snapshot_id") or f"sha256:{manifest_hash}"
    )
    manifest["manifest_sha256"] = manifest_hash
    return root, manifest


class _BootstrapLock:
    def __init__(self, root: Path):
        self.path = root / ".bootstrap.lock"
        self.descriptor: int | None = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and self._is_stale():
            self.path.unlink(missing_ok=True)
        try:
            self.descriptor = os.open(
                self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
        except FileExistsError as exc:
            raise BootstrapError("another bootstrap process holds the deployment lock") from exc
        os.write(self.descriptor, f"pid={os.getpid()}\n".encode())
        return self

    def _is_stale(self) -> bool:
        try:
            raw = self.path.read_text(encoding="utf-8").strip()
            pid = int(raw.removeprefix("pid="))
        except (OSError, ValueError):
            return True
        if pid == os.getpid():
            # A fresh one-shot container can reuse PID 1 from the failed run.
            return True
        try:
            os.kill(pid, 0)
        except (OSError, ProcessLookupError):
            return True
        return False

    def __exit__(self, *_args):
        if self.descriptor is not None:
            os.close(self.descriptor)
        self.path.unlink(missing_ok=True)


def bootstrap(
    snapshot_root: str | Path | None,
    *,
    state_root: str | Path,
    restore: bool = False,
    initialize: Callable[[], None] | None = None,
    restore_snapshot: Callable[[Path], None] | None = None,
    is_populated: Callable[[], bool] | None = None,
) -> BootstrapReport:
    """Prepare the DWH while refusing implicit replacement of existing data."""

    state_root = Path(state_root).resolve()
    ensure_artifact_directories(state_root)
    verified = verified_snapshot(snapshot_root, required_files={"hydro_dwh.dump"})
    snapshot_id = verified[1]["snapshot_id"] if verified else None
    initialize = initialize or (lambda: None)
    restore_snapshot = restore_snapshot or (lambda _root: None)
    is_populated = is_populated or (lambda: False)

    with _BootstrapLock(state_root):
        current = read_deployment_state(state_root)
        if (
            current.get("status") == "ready"
            and current.get("schema_version") == SCHEMA_VERSION
            and current.get("snapshot_id") == snapshot_id
            and not restore
        ):
            return BootstrapReport(
                "noop", SCHEMA_VERSION, snapshot_id, not bool(snapshot_id),
                "deployment state is already current",
            )

        populated = bool(is_populated())
        current_snapshot = current.get("snapshot_id")
        if verified and populated and current_snapshot != snapshot_id and not restore:
            raise BootstrapError(
                "existing DWH does not match this snapshot; rerun with --restore "
                "only after taking a backup"
            )

        pending = {
            "status": "initializing",
            "schema_version": SCHEMA_VERSION,
            "snapshot_id": snapshot_id,
            "started_at": _utc_now(),
        }
        write_deployment_state(state_root, pending)
        try:
            if verified:
                restore_snapshot(verified[0])
                action = "restored_snapshot"
                message = "checksum-verified snapshot restored"
            else:
                initialize()
                action = "migrated_existing" if populated else "initialized_empty"
                message = (
                    "existing schema migrated without replacing data"
                    if populated
                    else "empty schema initialized; no private snapshot was supplied"
                )
            ready = {
                **pending,
                "status": "ready",
                "action": action,
                "degraded": not bool(snapshot_id),
                "completed_at": _utc_now(),
            }
            if verified:
                ready["snapshot_manifest_sha256"] = verified[1]["manifest_sha256"]
            write_deployment_state(state_root, ready)
        except Exception as exc:
            write_deployment_state(
                state_root,
                {**pending, "status": "failed", "failed_at": _utc_now(), "error_type": type(exc).__name__},
            )
            raise

    return BootstrapReport(action, SCHEMA_VERSION, snapshot_id, not bool(snapshot_id), message)


def bootstrap_graph(
    snapshot_root: str | Path | None,
    *,
    state_root: str | Path,
    restore: bool = False,
    initialize_graph: Callable[[], None] | None = None,
    restore_graph: Callable[[Path, bool], None] | None = None,
    is_populated: Callable[[], bool] | None = None,
) -> BootstrapReport:
    """Initialize GraphDB or restore a verified graph without implicit replacement."""

    state_root = Path(state_root).resolve()
    ensure_artifact_directories(state_root)
    verified = verified_snapshot(
        snapshot_root,
        required_files={"hydro_kg.nq", "repository-config.ttl"},
    )
    snapshot_id = verified[1]["snapshot_id"] if verified else None
    if verified and "hydro_kg.nq" not in verified[1]["files"]:
        raise BootstrapError("snapshot manifest has no hydro_kg.nq")
    initialize_graph = initialize_graph or (lambda: None)
    restore_graph = restore_graph or (lambda _root, _replace: None)
    is_populated = is_populated or (lambda: False)

    with _BootstrapLock(state_root):
        current = read_deployment_state(state_root)
        if (
            current.get("graph_status") == "ready"
            and current.get("graph_snapshot_id") == snapshot_id
            and not restore
        ):
            return BootstrapReport(
                "noop", SCHEMA_VERSION, snapshot_id, not bool(snapshot_id),
                "knowledge graph state is already current",
            )
        populated = bool(is_populated())
        if (
            verified
            and populated
            and current.get("graph_snapshot_id") != snapshot_id
            and not restore
        ):
            raise BootstrapError(
                "existing knowledge graph does not match this snapshot; rerun with "
                "--restore only after taking a backup"
            )
        pending = {
            **current,
            "graph_status": "initializing",
            "graph_snapshot_id": snapshot_id,
            "graph_started_at": _utc_now(),
        }
        write_deployment_state(state_root, pending)
        try:
            if verified:
                restore_graph(verified[0], populated or restore)
                action = "restored_graph_snapshot"
                message = "checksum-verified knowledge graph restored"
            else:
                initialize_graph()
                action = "migrated_existing_graph" if populated else "initialized_empty_graph"
                message = "knowledge graph ready; no private snapshot was supplied"
            write_deployment_state(
                state_root,
                {
                    **pending,
                    "graph_status": "ready",
                    "graph_action": action,
                    "graph_degraded": not bool(snapshot_id),
                    "graph_completed_at": _utc_now(),
                },
            )
        except Exception as exc:
            write_deployment_state(
                state_root,
                {
                    **pending,
                    "graph_status": "failed",
                    "graph_failed_at": _utc_now(),
                    "graph_error_type": type(exc).__name__,
                },
            )
            raise
    return BootstrapReport(action, SCHEMA_VERSION, snapshot_id, not bool(snapshot_id), message)


def _parser_root() -> Path:
    return Path(__file__).resolve().parents[1] / "AI-For-Energy-parser"


def _dwh_loader():
    parser_root = _parser_root()
    if str(parser_root) not in sys.path:
        sys.path.insert(0, str(parser_root))
    from src.dwh.loader import DWHLoader

    return DWHLoader()


def _dwh_populated() -> bool:
    loader = _dwh_loader()
    from src.dwh.db import connect

    with connect(loader.config) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                "WHERE table_schema='public' AND table_type='BASE TABLE')"
            )
            return bool(cursor.fetchone()[0])


def _initialize_dwh() -> None:
    _dwh_loader().init_schema()


def _restore_dwh(snapshot_root: Path) -> None:
    dump = snapshot_root / "hydro_dwh.dump"
    if not dump.is_file():
        raise BootstrapError("verified snapshot has no hydro_dwh.dump")
    from src.dwh.config import DWHConfig

    parsed = urlsplit(DWHConfig.from_env().database_url)
    if parsed.scheme not in {"postgresql", "postgres"} or not parsed.hostname:
        raise BootstrapError("DWH_DATABASE_URL is not a supported PostgreSQL URL")
    database = parsed.path.lstrip("/")
    if not database or not parsed.username:
        raise BootstrapError("DWH_DATABASE_URL must include database and username")
    child_environment = os.environ.copy()
    if parsed.password:
        child_environment["PGPASSWORD"] = unquote(parsed.password)
    completed = subprocess.run(
        [
            "pg_restore", "--host", parsed.hostname,
            "--port", str(parsed.port or 5432), "--username", unquote(parsed.username),
            "--dbname", database, "--clean", "--if-exists", "--no-owner", "--no-acl",
            str(dump),
        ],
        check=False,
        env=child_environment,
    )
    if completed.returncode:
        raise BootstrapError(f"pg_restore failed with exit {completed.returncode}")
    _initialize_dwh()


def _graph_settings() -> tuple[str, str]:
    return (
        os.getenv("GRAPHDB_URL", "http://graphdb:7200").rstrip("/"),
        os.getenv("GRAPHDB_REPOSITORY", "hydro-kg"),
    )


def _graph_repository_config(repository: str) -> str:
    return f'''@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .
[] a rep:Repository ; rep:repositoryID "{repository}" ;
  rdfs:label "AI-SU Kazakhstan Water Knowledge Graph" ;
  rep:repositoryImpl [ rep:repositoryType "graphdb:SailRepository" ;
    sr:sailImpl [ sail:sailType "graphdb:Sail" ; graphdb:ruleset "empty" ;
      graphdb:enable-context-index "true" ] ] .
'''


def _graph_repository_exists(client, base: str, repository: str) -> bool:
    response = client.get(f"{base}/rest/repositories")
    response.raise_for_status()
    return any(str(item.get("id")) == repository for item in response.json())


def _ensure_graph_repository(snapshot_root: Path | None = None) -> None:
    import httpx

    base, repository = _graph_settings()
    with httpx.Client(timeout=60.0) as client:
        if _graph_repository_exists(client, base, repository):
            return
        config_path = snapshot_root / "repository-config.ttl" if snapshot_root else None
        config = (
            config_path.read_text(encoding="utf-8")
            if config_path and config_path.is_file()
            else _graph_repository_config(repository)
        )
        response = client.post(
            f"{base}/rest/repositories",
            files={"config": ("repository-config.ttl", config, "text/turtle")},
        )
        response.raise_for_status()


def _graph_populated() -> bool:
    import httpx

    base, repository = _graph_settings()
    with httpx.Client(timeout=30.0) as client:
        if not _graph_repository_exists(client, base, repository):
            return False
        response = client.get(
            f"{base}/repositories/{repository}",
            params={"query": "ASK { ?s ?p ?o }"},
            headers={"Accept": "application/sparql-results+json"},
        )
        response.raise_for_status()
        return bool(response.json().get("boolean"))


def _restore_graph(snapshot_root: Path, replace: bool) -> None:
    import httpx

    graph_path = snapshot_root / "hydro_kg.nq"
    _ensure_graph_repository(snapshot_root)
    base, repository = _graph_settings()
    statements = f"{base}/repositories/{repository}/statements"
    with httpx.Client(timeout=300.0) as client:
        if replace:
            response = client.delete(statements)
            response.raise_for_status()
        with graph_path.open("rb") as stream:
            response = client.post(
                statements,
                content=stream,
                headers={"Content-Type": "application/n-quads"},
            )
            response.raise_for_status()


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the AI-SU DWH and deployment state")
    parser.add_argument("--snapshot-root", default=os.getenv("AI_SU_SNAPSHOT_ROOT"))
    parser.add_argument("--state-root", default=os.getenv("AI_SU_DATA_ROOT", "/var/lib/ai-su"))
    parser.add_argument("--restore", action="store_true")
    parser.add_argument("--dwh-only", action="store_true", help="Accepted for Compose compatibility")
    parser.add_argument("--graph-only", action="store_true")
    args = parser.parse_args()
    if args.graph_only:
        report = bootstrap_graph(
            args.snapshot_root,
            state_root=args.state_root,
            restore=args.restore,
            initialize_graph=_ensure_graph_repository,
            restore_graph=_restore_graph,
            is_populated=_graph_populated,
        )
    else:
        report = bootstrap(
            args.snapshot_root,
            state_root=args.state_root,
            restore=args.restore,
            initialize=_initialize_dwh,
            restore_snapshot=_restore_dwh,
            is_populated=_dwh_populated,
        )
    print(json.dumps(asdict(report), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
