from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect, text


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DEFAULT_DWH_URL = (
    "postgresql+psycopg://hydro:hydro@localhost:5433/hydro_dwh"
)

MAX_SQL_ROWS = 500
MAX_GRAPH_ROWS = 500
SQL_TIMEOUT_MS = 8000
GRAPH_TIMEOUT_SECONDS = 20.0

# Only deterministic basin-scoped projections are visible to Decision/RAG.
# Nationwide/raw warehouse tables remain preserved but are not agent-queryable.
DWH_RAG_DATASETS = {
    "bridge_energy_relation",
    "bridge_hpp_hydrology_station",
    "bridge_hydro_scope_entity",
    "dim_energy_facility",
    "dim_energy_unit",
    "dim_hydrological_station",
    "vw_hydro_scope_entities",
    "vw_hydro_scope_map_points",
    "vw_hydro_scope_observations",
    "vw_hydrological_station_map",
    "vw_hydropost_observations",
    "vw_hydro_registry_directory",
    "vw_hydropower_generation_registry",
    "vw_hydropower_tariff_registry",
    "vw_hydropower_topology",
    "vw_hydropower_workforce_registry",
    "vw_hpp_hydrology_closure",
    "vw_hpp_hydrology_daily",
    "vw_hpp_hydrology_monthly",
    "vw_hpp_hydrology_quarterly",
    "vw_hpp_hydrology_quarterly_features",
    "vw_hpp_hydrology_quarterly_association",
}

SQL_WRITE_WORDS = {
    "insert",
    "update",
    "delete",
    "merge",
    "create",
    "alter",
    "drop",
    "truncate",
    "grant",
    "revoke",
    "copy",
    "call",
    "do",
    "vacuum",
    "analyze",
    "refresh",
    "reindex",
    "cluster",
    "comment",
    "security",
    "listen",
    "notify",
    "unlisten",
}

SPARQL_WRITE_WORDS = {
    "insert",
    "delete",
    "load",
    "clear",
    "create",
    "drop",
    "copy",
    "move",
    "add",
    "with",
}


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, dict):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return str(value)


def _dwh_engine():
    return create_engine(
        os.getenv("DWH_DATABASE_URL", DEFAULT_DWH_URL),
        pool_pre_ping=True,
        future=True,
    )


def _dataset_map(inspector) -> dict[str, str]:
    result: dict[str, str] = {}
    for name in inspector.get_table_names():
        if name in DWH_RAG_DATASETS:
            result[name] = "table"
    for name in inspector.get_view_names():
        if name in DWH_RAG_DATASETS:
            result[name] = "view"
    return result


def _quote(engine, name: str) -> str:
    return engine.dialect.identifier_preparer.quote(name)


def data_catalog(
    search: str | None = None,
    include_counts: bool = False,
) -> dict[str, Any]:
    """
    Return the basin-scoped DWH catalog available to the agent.

    Search only narrows the returned catalog for token efficiency. It never
    changes which scoped datasets are allowed. Raw/general warehouse tables are
    intentionally absent from Decision/RAG.
    """
    engine = _dwh_engine()
    try:
        inspector = inspect(engine)
        datasets = _dataset_map(inspector)

        tokens = [
            token.lower()
            for token in re.findall(r"[\w\-]+", search or "")
            if token.strip()
        ]

        rows: list[dict[str, Any]] = []

        for name, kind in sorted(datasets.items()):
            columns = inspector.get_columns(name)
            column_names = [str(col["name"]) for col in columns]

            if tokens:
                haystack = " ".join(
                    [name, kind, *column_names]
                ).lower()
                if not all(token in haystack for token in tokens):
                    continue

            item: dict[str, Any] = {
                "name": name,
                "kind": kind,
                "columns": [
                    {
                        "name": str(col["name"]),
                        "type": str(col["type"]),
                        "nullable": bool(col.get("nullable", True)),
                    }
                    for col in columns
                ],
            }

            try:
                item["primary_key"] = (
                    inspector.get_pk_constraint(name).get(
                        "constrained_columns"
                    )
                    or []
                )
            except Exception:
                item["primary_key"] = []

            try:
                item["foreign_keys"] = [
                    {
                        "columns": fk.get("constrained_columns") or [],
                        "referred_table": fk.get("referred_table"),
                        "referred_columns": fk.get("referred_columns") or [],
                    }
                    for fk in inspector.get_foreign_keys(name)
                ]
            except Exception:
                item["foreign_keys"] = []

            if include_counts:
                try:
                    with engine.connect() as conn:
                        item["row_count"] = int(
                            conn.execute(
                                text(
                                    f"SELECT COUNT(*) FROM "
                                    f"{_quote(engine, name)}"
                                )
                            ).scalar_one()
                        )
                except Exception as exc:
                    item["row_count"] = None
                    item["count_error"] = str(exc)

            rows.append(item)

        return {
            "database": "hydro_dwh",
            "dataset_count": len(rows),
            "search": search,
            "datasets": rows,
        }
    finally:
        engine.dispose()


def describe_dataset(dataset: str) -> dict[str, Any]:
    engine = _dwh_engine()
    try:
        inspector = inspect(engine)
        datasets = _dataset_map(inspector)

        if dataset not in datasets:
            raise ValueError(
                f"Unknown DWH dataset: {dataset}. "
                "Call get_data_catalog first."
            )

        columns = inspector.get_columns(dataset)

        result: dict[str, Any] = {
            "name": dataset,
            "kind": datasets[dataset],
            "columns": [
                {
                    "name": str(col["name"]),
                    "type": str(col["type"]),
                    "nullable": bool(col.get("nullable", True)),
                    "default": _json_safe(col.get("default")),
                }
                for col in columns
            ],
        }

        try:
            result["primary_key"] = (
                inspector.get_pk_constraint(dataset).get(
                    "constrained_columns"
                )
                or []
            )
        except Exception:
            result["primary_key"] = []

        try:
            result["foreign_keys"] = [
                {
                    "columns": fk.get("constrained_columns") or [],
                    "referred_table": fk.get("referred_table"),
                    "referred_columns": fk.get("referred_columns") or [],
                }
                for fk in inspector.get_foreign_keys(dataset)
            ]
        except Exception:
            result["foreign_keys"] = []

        with engine.connect() as conn:
            result["row_count"] = int(
                conn.execute(
                    text(
                        f"SELECT COUNT(*) FROM "
                        f"{_quote(engine, dataset)}"
                    )
                ).scalar_one()
            )

            if result["row_count"]:
                preview = conn.execute(
                    text(
                        f"SELECT * FROM {_quote(engine, dataset)} "
                        "LIMIT 5"
                    )
                )
                result["preview"] = [
                    {
                        str(key): _json_safe(value)
                        for key, value in row._mapping.items()
                    }
                    for row in preview
                ]
            else:
                result["preview"] = []

        return result
    finally:
        engine.dispose()


def _strip_sql_comments(sql: str) -> str:
    value = re.sub(
        r"/\*.*?\*/",
        " ",
        sql,
        flags=re.S,
    )
    value = re.sub(
        r"--[^\n\r]*",
        " ",
        value,
    )
    return value.strip()


def validate_readonly_sql(sql: str) -> str:
    if not sql or not sql.strip():
        raise ValueError("SQL is empty")

    clean = _strip_sql_comments(sql).strip()

    # Exactly one statement. A single trailing semicolon is accepted.
    if clean.endswith(";"):
        clean = clean[:-1].rstrip()

    if ";" in clean:
        raise ValueError(
            "Only one SQL statement is allowed"
        )

    lowered = clean.lower()
    first = re.match(r"^\s*([a-z]+)", lowered)
    if not first or first.group(1) not in {"select", "with"}:
        raise ValueError(
            "Only SELECT/WITH read-only SQL is allowed"
        )

    words = set(
        re.findall(r"\b[a-z_]+\b", lowered)
    )
    forbidden = sorted(
        word for word in SQL_WRITE_WORDS
        if word in words
    )
    if forbidden:
        raise ValueError(
            "Write/admin SQL is forbidden: "
            + ", ".join(forbidden)
        )

    # Avoid filesystem/network-style PostgreSQL helpers and long-running calls.
    blocked_fragments = (
        "pg_sleep",
        "dblink",
        "lo_import",
        "lo_export",
        "pg_read_file",
        "pg_ls_dir",
        "pg_stat_file",
    )
    for fragment in blocked_fragments:
        if fragment in lowered:
            raise ValueError(
                f"SQL function is not allowed: {fragment}"
            )

    return clean


def validate_scoped_sql(sql: str) -> str:
    """Reject SQL that references anything outside the basin-facing allowlist."""
    clean = validate_readonly_sql(sql)
    # ``FROM`` inside SQL expressions is not a relation reference. In
    # particular, EXTRACT(YEAR FROM observation_date) used to be interpreted
    # as a schema-qualified table named ``alias.observation_date``.
    relation_scan = re.sub(
        r"\bextract\s*\([^)]*\)", " ", clean, flags=re.I | re.S,
    )
    cte_names = {
        match.lower()
        for match in re.findall(r"(?:\bwith\b|,)\s*([a-z_][a-z0-9_]*)\s+as\s*\(", relation_scan, re.I)
    }
    sources = re.findall(
        r"\b(?:from|join)\s+((?:\"?[a-z_][a-z0-9_]*\"?\.)?\"?[a-z_][a-z0-9_]*\"?)",
        relation_scan,
        re.I,
    )
    for source in sources:
        name = source.rsplit(".", 1)[-1].strip('"').lower()
        if name not in DWH_RAG_DATASETS and name not in cte_names:
            raise ValueError("SQL references a dataset outside the Ile-Balkhash scope")
    return clean


def run_readonly_sql(
    sql: str,
    limit: int = 200,
) -> dict[str, Any]:
    """
    Execute arbitrary analytical SELECT/WITH SQL across the DWH.

    Safety is enforced in TWO layers:
    1) lexical read-only validator;
    2) PostgreSQL SET TRANSACTION READ ONLY + statement timeout.

    The LLM therefore gets full analytical read access (joins, aggregates,
    windows, CTEs) without permission to mutate the warehouse.
    """
    clean = validate_scoped_sql(sql)
    limit = max(
        1,
        min(int(limit), MAX_SQL_ROWS),
    )

    wrapped = (
        "SELECT * FROM ("
        + clean
        + f") AS agent_rag_query LIMIT {limit}"
    )

    engine = _dwh_engine()
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            try:
                conn.execute(
                    text("SET TRANSACTION READ ONLY")
                )
                conn.execute(
                    text(
                        "SET LOCAL statement_timeout = "
                        f"'{SQL_TIMEOUT_MS}ms'"
                    )
                )
                result = conn.execute(text(wrapped))

                rows = [
                    {
                        str(key): _json_safe(value)
                        for key, value in row._mapping.items()
                    }
                    for row in result
                ]

                columns = [
                    str(column)
                    for column in result.keys()
                ]

                transaction.rollback()

                return {
                    "sql": clean,
                    "row_count": len(rows),
                    "limit": limit,
                    "columns": columns,
                    "rows": rows,
                }
            except Exception:
                transaction.rollback()
                raise
    finally:
        engine.dispose()


def _graph_endpoint() -> str:
    base = os.getenv(
        "GRAPHDB_URL",
        "http://localhost:7201",
    ).rstrip("/")
    repo = os.getenv(
        "GRAPHDB_REPOSITORY",
        "hydro-kg",
    )
    return f"{base}/repositories/{repo}"


def _semantic_graph() -> str:
    return os.getenv(
        "GRAPHDB_SEMANTIC_GRAPH",
        "https://aiforenergy.kz/graph/semantic",
    )


def _provenance_graph() -> str:
    return os.getenv(
        "GRAPHDB_PROVENANCE_GRAPH",
        "https://aiforenergy.kz/graph/provenance",
    )


def _strip_sparql_preamble(query: str) -> str:
    value = query.strip()
    pattern = re.compile(
        r"^\s*(?:(?:PREFIX\s+[A-Za-z0-9_\-]*:\s*<[^>]+>)|"
        r"(?:BASE\s*<[^>]+>))\s*",
        re.I,
    )
    while True:
        next_value = pattern.sub(
            "",
            value,
            count=1,
        )
        if next_value == value:
            return value.strip()
        value = next_value


def validate_readonly_sparql(query: str) -> str:
    if not query or not query.strip():
        raise ValueError("SPARQL query is empty")

    clean = query.strip()
    core = _strip_sparql_preamble(clean)
    lowered = core.lower()

    first = re.match(
        r"^\s*([a-z]+)",
        lowered,
    )
    if not first or first.group(1) not in {
        "select",
        "ask",
        "construct",
        "describe",
    }:
        raise ValueError(
            "Only SELECT/ASK/CONSTRUCT/DESCRIBE SPARQL is allowed"
        )

    words = set(
        re.findall(r"\b[a-z_]+\b", lowered)
    )
    forbidden = sorted(
        word for word in SPARQL_WRITE_WORDS
        if word in words
    )
    if forbidden:
        raise ValueError(
            "SPARQL UPDATE is forbidden: "
            + ", ".join(forbidden)
        )

    if re.search(
        r"\bSERVICE\b",
        clean,
        flags=re.I,
    ):
        raise ValueError(
            "Federated SERVICE queries are disabled"
        )

    return clean


def _bounded_sparql(
    query: str,
    limit: int,
) -> str:
    clean = validate_readonly_sparql(query)
    core = _strip_sparql_preamble(clean)

    if re.match(
        r"^\s*ask\b",
        core,
        flags=re.I,
    ):
        return clean

    limit = max(
        1,
        min(int(limit), MAX_GRAPH_ROWS),
    )

    match = re.search(
        r"\bLIMIT\s+(\d+)",
        clean,
        flags=re.I,
    )
    if match:
        current = int(match.group(1))
        if current > limit:
            clean = (
                clean[: match.start(1)]
                + str(limit)
                + clean[match.end(1):]
            )
        return clean

    return clean.rstrip() + f"\nLIMIT {limit}"


def run_readonly_sparql(
    query: str,
    limit: int = 200,
) -> dict[str, Any]:
    bounded = _bounded_sparql(
        query,
        limit,
    )

    response = httpx.post(
        _graph_endpoint(),
        data={"query": bounded},
        headers={
            "Accept": "application/sparql-results+json",
        },
        timeout=GRAPH_TIMEOUT_SECONDS,
    )
    response.raise_for_status()

    content_type = response.headers.get(
        "content-type",
        "",
    ).lower()

    # SELECT / ASK
    if "sparql-results+json" in content_type or (
        response.text.lstrip().startswith("{")
    ):
        data = response.json()

        if "boolean" in data:
            return {
                "query": bounded,
                "boolean": bool(data["boolean"]),
            }

        rows = []
        for binding in (
            data.get("results", {})
            .get("bindings", [])
        ):
            rows.append(
                {
                    key: value.get("value")
                    for key, value in binding.items()
                }
            )

        return {
            "query": bounded,
            "row_count": len(rows),
            "rows": rows,
        }

    # CONSTRUCT/DESCRIBE fallback if GraphDB returns RDF text.
    return {
        "query": bounded,
        "content_type": content_type,
        "text": response.text[:30000],
        "truncated": len(response.text) > 30000,
    }


def _escape_sparql_literal(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
    )


def graph_schema() -> dict[str, Any]:
    graph = _semantic_graph()

    types = run_readonly_sparql(
        f"""
        SELECT ?type (COUNT(?s) AS ?count)
        WHERE {{
          GRAPH <{graph}> {{
            ?s a ?type .
          }}
        }}
        GROUP BY ?type
        ORDER BY DESC(?count)
        """,
        limit=100,
    )

    predicates = run_readonly_sparql(
        f"""
        SELECT ?predicate (COUNT(*) AS ?count)
        WHERE {{
          GRAPH <{graph}> {{
            ?s ?predicate ?o .
          }}
        }}
        GROUP BY ?predicate
        ORDER BY DESC(?count)
        """,
        limit=100,
    )

    return {
        "semantic_graph": graph,
        "types": types.get("rows", []),
        "predicates": predicates.get("rows", []),
    }


def search_graph(
    query: str,
    limit: int = 80,
) -> dict[str, Any]:
    value = _escape_sparql_literal(query)
    graph = _semantic_graph()

    sparql_query = f"""
    SELECT DISTINCT ?subject ?predicate ?object
    WHERE {{
      GRAPH <{graph}> {{
        ?subject ?predicate ?object .
        FILTER(
          CONTAINS(
            LCASE(STR(?subject)),
            LCASE("{value}")
          )
          ||
          CONTAINS(
            LCASE(STR(?object)),
            LCASE("{value}")
          )
        )
      }}
    }}
    ORDER BY ?subject ?predicate
    """

    result = run_readonly_sparql(
        sparql_query,
        limit=limit,
    )
    result["search"] = query
    result["graph"] = graph
    return result


def _validate_iri(iri: str) -> str:
    value = str(iri).strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(
            "Graph entity IRI must be http/https"
        )
    if any(char in value for char in "<>\" \n\r\t"):
        raise ValueError(
            "Invalid characters in entity IRI"
        )
    return value


def graph_neighborhood(
    iri: str,
    limit: int = 120,
    include_provenance: bool = False,
) -> dict[str, Any]:
    entity = _validate_iri(iri)

    graphs = [_semantic_graph()]
    if include_provenance:
        graphs.append(_provenance_graph())

    all_rows: list[dict[str, Any]] = []

    for graph in graphs:
        query = f"""
        SELECT ?direction ?subject ?predicate ?object
        WHERE {{
          GRAPH <{graph}> {{
            {{
              BIND("out" AS ?direction)
              BIND(<{entity}> AS ?subject)
              <{entity}> ?predicate ?object .
            }}
            UNION
            {{
              BIND("in" AS ?direction)
              ?subject ?predicate <{entity}> .
              BIND(<{entity}> AS ?object)
            }}
          }}
        }}
        ORDER BY ?direction ?predicate
        """

        result = run_readonly_sparql(
            query,
            limit=limit,
        )

        for row in result.get("rows", []):
            all_rows.append(
                {
                    **row,
                    "graph": graph,
                }
            )

    return {
        "iri": entity,
        "row_count": len(all_rows),
        "rows": all_rows[
            : max(
                1,
                min(int(limit), MAX_GRAPH_ROWS),
            )
        ],
    }
