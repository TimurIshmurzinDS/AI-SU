"""Isolated clean-host container smoke with restart persistence proof."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EXPECTED_BASINS = {
    "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
    "NURA_SARYSU", "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
}
CHECKS = (
    "image_build", "schema_bootstrap", "health", "readiness", "spa",
    "eight_basin_map_catalog", "database_persistence", "artifact_persistence",
)


class SmokeFailure(RuntimeError):
    pass


def _run(compose: list[str], *arguments: str, capture: bool = False) -> str:
    result = subprocess.run(
        [*compose, *arguments], cwd=ROOT, text=True,
        capture_output=capture, check=False,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise SmokeFailure(f"Compose command failed ({result.returncode}): {detail[-1000:]}")
    return (result.stdout or "").strip()


def _request(url: str, *, json_response: bool = True):
    with urllib.request.urlopen(url, timeout=5) as response:
        payload = response.read()
        if response.status != 200:
            raise SmokeFailure(f"HTTP {response.status}: {url}")
    return json.loads(payload) if json_response else payload.decode("utf-8", "replace")


def _wait_ready(base_url: str, seconds: int = 180) -> dict:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            payload = _request(f"{base_url}/api/ready")
            if payload.get("status") == "ready":
                return payload
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(2)
    raise SmokeFailure(f"readiness timeout after {seconds} seconds")


def _seed_persistence(compose: list[str], token: str) -> None:
    sql = (
        "CREATE TABLE IF NOT EXISTS ai_su_smoke_sentinel "
        "(token TEXT PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()); "
        f"INSERT INTO ai_su_smoke_sentinel(token) VALUES ('{token}') "
        "ON CONFLICT DO NOTHING;"
    )
    _run(
        compose, "exec", "-T", "dwh-postgres", "psql", "-v", "ON_ERROR_STOP=1",
        "-U", "hydro", "-d", "hydro_dwh", "-c", sql,
    )
    code = (
        "from pathlib import Path; "
        f"p=Path('/var/lib/ai-su/artifacts/smoke-{token}.txt'); "
        "p.parent.mkdir(parents=True,exist_ok=True); p.write_text('persistent',encoding='utf-8')"
    )
    _run(compose, "exec", "-T", "app", "python", "-c", code)


def _verify_persistence(compose: list[str], token: str) -> None:
    count = _run(
        compose, "exec", "-T", "dwh-postgres", "psql", "-U", "hydro",
        "-d", "hydro_dwh", "-At", "-c",
        f"SELECT COUNT(*) FROM ai_su_smoke_sentinel WHERE token='{token}';",
        capture=True,
    )
    if count.strip() != "1":
        raise SmokeFailure("DWH sentinel did not survive restart")
    code = (
        "from pathlib import Path; "
        f"raise SystemExit(0 if Path('/var/lib/ai-su/artifacts/smoke-{token}.txt').read_text()=='persistent' else 1)"
    )
    _run(compose, "exec", "-T", "app", "python", "-c", code)


def smoke(project: str, env_file: Path, port: int, *, cleanup: bool) -> dict:
    if not project.startswith("ai-su-smoke-"):
        raise SmokeFailure("smoke project name must start with ai-su-smoke-")
    compose = [
        "docker", "compose", "--project-directory", str(ROOT), "--env-file",
        str(env_file), "--project-name", project, "--profile", "core",
    ]
    base_url = f"http://127.0.0.1:{port}"
    token = uuid.uuid4().hex
    completed: list[str] = []
    isolated_ports = {
        "AI_SU_PORT": str(port),
        "APP_DB_PORT": str(port + 1),
        "DWH_DB_PORT": str(port + 2),
    }
    previous_ports = {key: os.environ.get(key) for key in isolated_ports}
    os.environ.update(isolated_ports)
    try:
        _run(compose, "up", "--build", "-d")
        completed.extend(("image_build", "schema_bootstrap"))
        _wait_ready(base_url)
        health = _request(f"{base_url}/api/health")
        if health.get("status") != "ok":
            raise SmokeFailure("health endpoint did not report ok")
        completed.extend(("health", "readiness"))
        spa = _request(f"{base_url}/", json_response=False)
        if "<div id=\"root\"></div>" not in spa or "AI-SU" not in spa:
            raise SmokeFailure("compiled SPA was not served")
        completed.append("spa")
        basins = _request(f"{base_url}/api/gis/qgis/basins")
        ids = {item.get("properties", {}).get("basin_id") for item in basins.get("features", [])}
        if ids != EXPECTED_BASINS:
            raise SmokeFailure(f"expected all eight basin IDs, received {sorted(ids)}")
        completed.append("eight_basin_map_catalog")
        _seed_persistence(compose, token)
        _run(compose, "restart", "dwh-postgres", "app")
        _wait_ready(base_url)
        _verify_persistence(compose, token)
        completed.extend(("database_persistence", "artifact_persistence"))
        return {"status": "PASS", "project": project, "checks": completed}
    except Exception:
        subprocess.run([*compose, "ps"], cwd=ROOT, check=False)
        subprocess.run(
            [*compose, "logs", "--tail", "160", "app", "app-migrate", "dwh-init", "dwh-postgres"],
            cwd=ROOT, check=False,
        )
        raise
    finally:
        if cleanup:
            # Destructive cleanup is bounded to a validated, smoke-owned project.
            subprocess.run(
                [*compose, "down", "--volumes", "--remove-orphans"],
                cwd=ROOT, check=False,
            )
        for key, previous in previous_ports.items():
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--project-name", default=f"ai-su-smoke-{uuid.uuid4().hex[:8]}")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--cleanup", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        print(json.dumps({"status": "DRY_RUN", "checks": list(CHECKS)}, indent=2))
        return
    if not args.env_file.is_file():
        raise SystemExit(f"environment file is missing: {args.env_file}")
    try:
        report = smoke(args.project_name, args.env_file.resolve(), args.port, cleanup=args.cleanup)
    except SmokeFailure as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, indent=2))
        raise SystemExit(1) from exc
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
