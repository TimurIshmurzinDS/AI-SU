"""Restore the deployment snapshot into isolated temporary targets and verify it."""

from __future__ import annotations

import json
import os
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "release" / "staging" / "hf-dataset" / "deployment_snapshot"
MANIFEST = SNAPSHOT / "ai-energy-deployment-snapshot.json"
REPORT = ROOT / "release" / "deployment_snapshot_restore_verification.json"


def run(command: list[str], *, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    completed = subprocess.run(
        command, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
    )
    if completed.returncode != 0:
        raise RuntimeError(f"command failed ({completed.returncode}): {' '.join(command[:4])}")
    return completed


def database_url_for(url: str, database: str) -> str:
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc, f"/{database}", parsed.query, parsed.fragment))


def counts(url: str) -> dict[str, object]:
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables = sorted(inspector.get_table_names(schema="public"))
        views = sorted(inspector.get_view_names(schema="public"))
        rows = {}
        with engine.connect() as connection:
            for table in tables:
                escaped = table.replace('"', '""')
                rows[table] = int(connection.execute(text(f'SELECT COUNT(*) FROM "{escaped}"')).scalar() or 0)
        return {"tables": len(tables), "views": len(views), "table_rows_sum": sum(rows.values()), "table_row_counts": rows}
    finally:
        engine.dispose()


def repository_ttl(repository: str) -> str:
    return f'''@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .
[] a rep:Repository ; rep:repositoryID "{repository}" ; rdfs:label "AI Energy restore verification" ;
  rep:repositoryImpl [ rep:repositoryType "graphdb:SailRepository" ;
    sr:sailImpl [ sail:sailType "graphdb:Sail" ; graphdb:ruleset "empty" ;
      graphdb:enable-context-index "true" ] ] .
'''


def query_count(client: httpx.Client, endpoint: str, query: str) -> int:
    response = client.get(endpoint, params={"query": query}, headers={"Accept": "application/sparql-results+json"})
    response.raise_for_status()
    return int(response.json()["results"]["bindings"][0]["count"]["value"])


def main() -> None:
    load_dotenv(ROOT / ".env", override=True)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    suffix = uuid.uuid4().hex[:10]
    temp_database = f"ai_energy_restore_{suffix}"
    temp_repository = f"ai-energy-restore-{suffix}"
    dump_inside = f"/tmp/{temp_database}.dump"
    graphdb = os.getenv("GRAPHDB_URL", "http://localhost:7201").rstrip("/")
    dwh_created = False
    repository_created = False
    dwh_actual = None
    graph_actual = None
    try:
        run(["docker", "exec", "hydro-data-platform-dwh", "createdb", "-U", "hydro", temp_database])
        dwh_created = True
        run(["docker", "cp", str(SNAPSHOT / "hydro_dwh.dump"), f"hydro-data-platform-dwh:{dump_inside}"])
        run([
            "docker", "exec", "hydro-data-platform-dwh", "pg_restore", "-U", "hydro",
            "-d", temp_database, "--no-owner", "--no-acl", dump_inside,
        ])
        dwh_actual = counts(database_url_for(os.environ["DWH_DATABASE_URL"], temp_database))
        if dwh_actual != manifest["dwh"]:
            raise RuntimeError("restored DWH counts do not match the export manifest")

        with httpx.Client(timeout=300.0) as client:
            response = client.post(
                f"{graphdb}/rest/repositories",
                files={"config": ("repository.ttl", repository_ttl(temp_repository), "text/turtle")},
            )
            response.raise_for_status()
            repository_created = True
            endpoint = f"{graphdb}/repositories/{temp_repository}"
            response = client.post(
                f"{endpoint}/statements",
                content=(SNAPSHOT / "hydro_kg.nq").read_bytes(),
                headers={"Content-Type": "application/n-quads"},
            )
            response.raise_for_status()
            context_counts = {
                context: query_count(
                    client, endpoint,
                    f"SELECT (COUNT(*) AS ?count) WHERE {{ GRAPH <{context}> {{ ?s ?p ?o }} }}",
                )
                for context in manifest["graphdb"]["named_graph_counts"]
            }
            graph_actual = {
                "total_triples": query_count(client, endpoint, "SELECT (COUNT(*) AS ?count) WHERE { ?s ?p ?o }"),
                "named_graph_counts": context_counts,
            }
            expected_graph = {
                "total_triples": manifest["graphdb"]["total_triples"],
                "named_graph_counts": manifest["graphdb"]["named_graph_counts"],
            }
            if graph_actual != expected_graph:
                raise RuntimeError("restored GraphDB counts do not match the export manifest")
    finally:
        if repository_created:
            with httpx.Client(timeout=60.0) as client:
                client.delete(f"{graphdb}/rest/repositories/{temp_repository}").raise_for_status()
        if dwh_created:
            run(["docker", "exec", "hydro-data-platform-dwh", "dropdb", "-U", "hydro", "--force", temp_database])
            subprocess.run(
                ["docker", "exec", "hydro-data-platform-dwh", "rm", "-f", dump_inside],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
            )

    manifest["restore_verification"] = "VERIFIED"
    manifest["restore_verified_at"] = datetime.now(timezone.utc).isoformat()
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = {
        "schema": "ai-energy-deployment-restore-verification/v1",
        "created_at": manifest["restore_verified_at"],
        "status": "PASS",
        "temporary_targets_removed": True,
        "dwh": dwh_actual,
        "graphdb": graph_actual,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "PASS", "dwh_table_rows_sum": dwh_actual["table_rows_sum"],
        "graphdb_total_triples": graph_actual["total_triples"],
        "temporary_targets_removed": True,
    }, indent=2))


if __name__ == "__main__":
    main()
