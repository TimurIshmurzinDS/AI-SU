"""Export the live DWH and GraphDB state for a reproducible private hand-off."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release" / "staging" / "hf-dataset" / "deployment_snapshot"
DUMP = OUT / "hydro_dwh.dump"
NQUADS = OUT / "hydro_kg.nq"
MANIFEST = OUT / "ai-energy-deployment-snapshot.json"
REPOSITORY_CONFIG = OUT / "repository-config.ttl"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dwh_counts(url: str) -> dict[str, object]:
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        tables = sorted(inspector.get_table_names(schema="public"))
        views = sorted(inspector.get_view_names(schema="public"))
        counts = {}
        with engine.connect() as connection:
            for table in tables:
                escaped = table.replace('"', '""')
                counts[table] = int(
                    connection.execute(text(f'SELECT COUNT(*) FROM "{escaped}"')).scalar() or 0
                )
        return {
            "tables": len(tables),
            "views": len(views),
            "table_rows_sum": sum(counts.values()),
            "table_row_counts": counts,
        }
    finally:
        engine.dispose()


def sparql_count(client: httpx.Client, endpoint: str, query: str) -> int:
    response = client.get(
        endpoint,
        params={"query": query},
        headers={"Accept": "application/sparql-results+json"},
    )
    response.raise_for_status()
    return int(response.json()["results"]["bindings"][0]["count"]["value"])


def repository_config(repository: str) -> str:
    return f'''@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix rep: <http://www.openrdf.org/config/repository#> .
@prefix sr: <http://www.openrdf.org/config/repository/sail#> .
@prefix sail: <http://www.openrdf.org/config/sail#> .
@prefix graphdb: <http://www.ontotext.com/config/graphdb#> .
[] a rep:Repository ; rep:repositoryID "{repository}" ;
  rdfs:label "AI for Energy Hydro Knowledge Graph" ;
  rep:repositoryImpl [ rep:repositoryType "graphdb:SailRepository" ;
    sr:sailImpl [ sail:sailType "graphdb:Sail" ; graphdb:ruleset "empty" ;
      graphdb:enable-context-index "true" ; graphdb:enablePredicateList "true" ;
      graphdb:enable-literal-index "true" ; graphdb:in-memory-literal-properties "true" ] ] .
'''


def main() -> None:
    load_dotenv(ROOT / ".env", override=True)
    dwh_url = os.environ["DWH_DATABASE_URL"]
    graphdb = os.getenv("GRAPHDB_URL", "http://localhost:7201").rstrip("/")
    repository = os.getenv("GRAPHDB_REPOSITORY", "hydro-kg")
    endpoint = f"{graphdb}/repositories/{repository}"
    OUT.mkdir(parents=True, exist_ok=True)
    REPOSITORY_CONFIG.write_text(repository_config(repository), encoding="utf-8")

    with DUMP.open("wb") as target:
        completed = subprocess.run(
            [
                "docker", "exec", "-i", "hydro-data-platform-dwh",
                "pg_dump", "-U", "hydro", "-d", "hydro_dwh",
                "--format=custom", "--no-owner", "--no-acl",
            ],
            stdout=target,
            stderr=subprocess.PIPE,
            check=False,
        )
    if completed.returncode != 0 or DUMP.stat().st_size == 0:
        raise RuntimeError(f"pg_dump failed with exit {completed.returncode}")

    with httpx.Client(timeout=120.0) as client:
        statements = client.get(
            f"{endpoint}/statements",
            headers={"Accept": "application/n-quads"},
        )
        statements.raise_for_status()
        NQUADS.write_bytes(statements.content)
        total_triples = sparql_count(
            client, endpoint, "SELECT (COUNT(*) AS ?count) WHERE { ?s ?p ?o }"
        )
        contexts_response = client.get(
            f"{endpoint}/contexts",
            headers={"Accept": "application/sparql-results+json"},
        )
        contexts_response.raise_for_status()
        contexts = sorted(
            binding["contextID"]["value"]
            for binding in contexts_response.json()["results"]["bindings"]
        )
        context_counts = {
            context: sparql_count(
                client,
                endpoint,
                f"SELECT (COUNT(*) AS ?count) WHERE {{ GRAPH <{context}> {{ ?s ?p ?o }} }}",
            )
            for context in contexts
        }

    dwh = dwh_counts(dwh_url)
    manifest = {
        "schema": "ai-energy-deployment-snapshot/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash basin application data",
        "visibility": "private collaborator hand-off",
        "contains_application_user_database": False,
        "dwh": dwh,
        "graphdb": {
            "repository": repository,
            "total_triples": total_triples,
            "named_graph_counts": context_counts,
        },
        "files": {
            DUMP.name: {"sha256": sha(DUMP), "bytes": DUMP.stat().st_size},
            NQUADS.name: {"sha256": sha(NQUADS), "bytes": NQUADS.stat().st_size},
            REPOSITORY_CONFIG.name: {
                "sha256": sha(REPOSITORY_CONFIG), "bytes": REPOSITORY_CONFIG.stat().st_size
            },
        },
        "restore_verification": "PENDING",
    }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "dwh_table_rows_sum": dwh["table_rows_sum"],
        "dwh_tables": dwh["tables"],
        "dwh_views": dwh["views"],
        "graphdb_total_triples": total_triples,
        "graphdb_named_graphs": len(context_counts),
        "files": manifest["files"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
