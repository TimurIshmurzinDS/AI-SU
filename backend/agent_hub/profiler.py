from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text


ROOT = Path(__file__).resolve().parents[2]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
load_dotenv(ROOT / ".env")

DEFAULT_DWH_URL = (
    "postgresql+psycopg://hydro:hydro@localhost:5433/hydro_dwh"
)

KNOWN_COUNT_OBJECTS = (
    "dim_source",
    "dim_document",
    "dim_entity",
    "dim_parameter",
    "dim_hydrological_station",
    "fact_observation",
    "fact_provenance",
)


def _safe_scalar(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _compact_json(payload: Any, max_items: int = 40) -> Any:
    if isinstance(payload, dict):
        out = {}
        for idx, (key, value) in enumerate(payload.items()):
            if idx >= max_items:
                out["_truncated"] = True
                break
            if isinstance(value, dict):
                out[key] = _compact_json(value, max_items=20)
            elif isinstance(value, list):
                out[key] = [
                    _compact_json(x, max_items=10) if isinstance(x, dict) else _safe_scalar(x)
                    for x in value[:20]
                ]
            else:
                out[key] = _safe_scalar(value)
        return out
    return _safe_scalar(payload)


def _quote(engine, name: str) -> str:
    return engine.dialect.identifier_preparer.quote(name)


def dwh_snapshot() -> dict[str, Any]:
    url = os.getenv("DWH_DATABASE_URL", DEFAULT_DWH_URL)
    engine = create_engine(url, pool_pre_ping=True, future=True)
    try:
        inspector = inspect(engine)
        tables = sorted(inspector.get_table_names())
        views = sorted(inspector.get_view_names())
        counts: dict[str, int | None] = {}
        view_counts: dict[str, int | None] = {}

        with engine.connect() as conn:
            for name in tables:
                try:
                    counts[name] = int(
                        conn.execute(
                            text(f"SELECT COUNT(*) FROM {_quote(engine, name)}")
                        ).scalar_one()
                    )
                except Exception:
                    counts[name] = None
            for name in views:
                try:
                    view_counts[name] = int(
                        conn.execute(
                            text(f"SELECT COUNT(*) FROM {_quote(engine, name)}")
                        ).scalar_one()
                    )
                except Exception:
                    view_counts[name] = None

        observation_range = None
        observation_columns: list[str] = []
        if "fact_observation" in tables:
            observation_columns = [
                col["name"] for col in inspector.get_columns("fact_observation")
            ]
            time_col = next(
                (
                    candidate
                    for candidate in (
                        "observed_at",
                        "observation_time",
                        "observed_on",
                        "timestamp",
                        "valid_time",
                        "date",
                    )
                    if candidate in observation_columns
                ),
                None,
            )
            if time_col:
                try:
                    with engine.connect() as conn:
                        row = conn.execute(
                            text(
                                f"""
                                SELECT MIN({_quote(engine, time_col)}) AS min_value,
                                       MAX({_quote(engine, time_col)}) AS max_value
                                FROM {_quote(engine, 'fact_observation')}
                                """
                            )
                        ).mappings().one()
                    observation_range = {
                        "column": time_col,
                        "min": row["min_value"],
                        "max": row["max_value"],
                    }
                except Exception as exc:
                    observation_range = {"error": str(exc)}

        return {
            "status": "ok",
            "tables": len(tables),
            "views": len(views),
            "table_names": tables,
            "view_names": views,
            "counts": counts,
            "view_counts": view_counts,
            "fact_observation_columns": observation_columns,
            "observation_range": observation_range,
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}
    finally:
        engine.dispose()


def observation_stats() -> dict[str, Any]:
    base = dwh_snapshot()
    result = {
        "status": base.get("status"),
        "fact_observation": base.get("counts", {}).get("fact_observation"),
        "hydrological_stations": base.get("counts", {}).get("dim_hydrological_station"),
        "parameters": base.get("counts", {}).get("dim_parameter"),
        "range": base.get("observation_range"),
    }

    url = os.getenv("DWH_DATABASE_URL", DEFAULT_DWH_URL)
    engine = create_engine(url, pool_pre_ping=True, future=True)
    try:
        inspector = inspect(engine)
        views = set(inspector.get_view_names())
        if "vw_hydropost_observations" in views:
            cols = {
                col["name"]
                for col in inspector.get_columns("vw_hydropost_observations")
            }
            if "parameter_name" in cols:
                with engine.connect() as conn:
                    rows = conn.execute(
                        text(
                            """
                            SELECT parameter_name, COUNT(*) AS n
                            FROM vw_hydropost_observations
                            GROUP BY parameter_name
                            ORDER BY parameter_name
                            """
                        )
                    ).mappings()
                    result["hydropost_parameters"] = {
                        str(row["parameter_name"]): int(row["n"])
                        for row in rows
                    }
    except Exception as exc:
        result["detail_error"] = str(exc)
    finally:
        engine.dispose()
    return result


def _graph_count(graph_iri: str) -> int | None:
    base = os.getenv("GRAPHDB_URL", "http://localhost:7201").rstrip("/")
    repo = os.getenv("GRAPHDB_REPOSITORY", "hydro-kg")
    endpoint = f"{base}/repositories/{repo}"
    query = (
        "SELECT (COUNT(*) AS ?count) WHERE { "
        f"GRAPH <{graph_iri}> {{ ?s ?p ?o }} "
        "}"
    )
    try:
        response = httpx.get(
            endpoint,
            params={"query": query},
            headers={"Accept": "application/sparql-results+json"},
            timeout=15.0,
        )
        response.raise_for_status()
        bindings = response.json()["results"]["bindings"]
        return int(bindings[0]["count"]["value"]) if bindings else 0
    except Exception:
        return None


def _named_graph_counts() -> dict[str, int] | None:
    """Return the complete named-graph inventory in one bounded query."""
    base = os.getenv("GRAPHDB_URL", "http://localhost:7201").rstrip("/")
    repo = os.getenv("GRAPHDB_REPOSITORY", "hydro-kg")
    endpoint = f"{base}/repositories/{repo}"
    query = (
        "SELECT ?g (COUNT(*) AS ?count) WHERE { "
        "GRAPH ?g { ?s ?p ?o } "
        "} GROUP BY ?g ORDER BY ?g"
    )
    try:
        response = httpx.get(
            endpoint,
            params={"query": query},
            headers={"Accept": "application/sparql-results+json"},
            timeout=30.0,
        )
        response.raise_for_status()
        return {
            str(binding["g"]["value"]): int(binding["count"]["value"])
            for binding in response.json()["results"]["bindings"]
        }
    except Exception:
        return None


def graph_snapshot() -> dict[str, Any]:
    semantic_graph = os.getenv(
        "GRAPHDB_SEMANTIC_GRAPH",
        "https://aiforenergy.kz/graph/semantic",
    )
    provenance_graph = os.getenv(
        "GRAPHDB_PROVENANCE_GRAPH",
        "https://aiforenergy.kz/graph/provenance",
    )
    reference_graph = os.getenv(
        "GRAPHDB_HYDRO_REFERENCE_GRAPH",
        "https://aiforenergy.kz/graph/hydro-reference",
    )
    named_counts = _named_graph_counts()
    semantic = named_counts.get(semantic_graph, 0) if named_counts is not None else None
    provenance = named_counts.get(provenance_graph, 0) if named_counts is not None else None
    reference = named_counts.get(reference_graph, 0) if named_counts is not None else None
    application_total = (
        semantic + provenance
        if semantic is not None and provenance is not None
        else None
    )
    named_total = sum(named_counts.values()) if named_counts is not None else None
    return {
        "semantic_graph": semantic_graph,
        "provenance_graph": provenance_graph,
        "hydro_reference_graph": reference_graph,
        "semantic_triples": semantic,
        "provenance_triples": provenance,
        "application_knowledge_triples": application_total,
        "knowledge_triples_total": application_total,
        "hydro_reference_triples": reference,
        "named_graph_counts": named_counts or {},
        "total_named_graph_triples": named_total,
        "status": "ok" if named_counts is not None else "error",
    }


def parser_latest_run() -> dict[str, Any]:
    path = (
        PARSER_ROOT
        / "storage/orchestration/scheduled/latest.json"
    )

    if not path.exists():
        return {
            "status": "not_found",
            "successful": False,
            "path": str(path),
        }

    try:
        payload = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

        def find_value(
            obj: Any,
            keys: tuple[str, ...],
        ) -> Any:
            if isinstance(obj, dict):
                for key in keys:
                    if key in obj:
                        return obj.get(key)

                for value in obj.values():
                    found = find_value(
                        value,
                        keys,
                    )
                    if found is not None:
                        return found

            elif isinstance(obj, list):
                for item in obj:
                    found = find_value(
                        item,
                        keys,
                    )
                    if found is not None:
                        return found

            return None

        raw_code = find_value(
            payload,
            (
                "returncode",
                "return_code",
                "exit_code",
                "code",
            ),
        )

        try:
            returncode = (
                int(raw_code)
                if raw_code is not None
                else None
            )
        except Exception:
            returncode = None

        raw_status = find_value(
            payload,
            (
                "status",
                "final_status",
                "result",
            ),
        )

        status_text = str(
            raw_status or ""
        ).strip().lower()

        success_statuses = {
            "ok",
            "success",
            "successful",
            "completed",
            "passed",
            "healthy",
        }

        failure_statuses = {
            "failed",
            "failure",
            "error",
            "unhealthy",
        }

        if returncode is not None:
            successful = (
                returncode == 0
            )
        elif status_text in success_statuses:
            successful = True
        elif status_text in failure_statuses:
            successful = False
        else:
            successful = False

        code_meaning = {
            0: (
                "pipeline OK + "
                "acceptance OK"
            ),
            10: "pipeline failed",
            20: "acceptance failed",
            30: (
                "pipeline + "
                "acceptance failed"
            ),
        }.get(
            returncode,
            None,
        )

        return {
            "status": (
                "ok"
                if successful
                else "failed"
            ),
            "successful": successful,
            "returncode": returncode,
            "returncode_meaning": (
                code_meaning
            ),
            "reported_status": (
                raw_status
            ),
            "path": str(path),
            "payload": _compact_json(
                payload
            ),
        }

    except Exception as exc:
        return {
            "status": "error",
            "successful": False,
            "path": str(path),
            "error": str(exc),
        }



def source_coverage() -> dict[str, Any]:
    audit = (
        PARSER_ROOT
        / "storage/discovery/kazhydromet_archive_audit_2025/archive_audit_2025.json"
    )
    if not audit.exists():
        return {
            "status": "not_found",
            "kazhydromet_2025_audit": str(audit),
        }

    try:
        data = json.loads(audit.read_text(encoding="utf-8"))
        regions = {}
        for key, item in (data.get("regions") or {}).items():
            coverage = item.get("coverage") or {}
            regions[key] = {
                "resources_2025": item.get("resources_2025"),
                "min_date": coverage.get("min_date"),
                "max_date": coverage.get("max_date"),
                "unique_days": coverage.get("unique_days"),
                "months": coverage.get("months"),
            }
        return {
            "status": "ok",
            "note": (
                "Missing periods are source coverage gaps when the public "
                "archive exposes no matching documents; they are not zero values."
            ),
            "kazhydromet_2025": regions,
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def platform_snapshot() -> dict[str, Any]:
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dwh": dwh_snapshot(),
        "graph": graph_snapshot(),
        "parser_latest": parser_latest_run(),
        "source_coverage": source_coverage(),
    }
