from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal


CheckStatus = Literal[
    "PASS",
    "WARN",
    "FAIL",
]


@dataclass
class AcceptanceCheck:
    name: str
    status: CheckStatus
    message: str
    details: dict = field(
        default_factory=dict
    )


@dataclass
class AcceptanceResult:
    checks: list[AcceptanceCheck]

    passed: int = 0
    warned: int = 0
    failed: int = 0

    @property
    def healthy(self) -> bool:
        return self.failed == 0


def _check(
    name: str,
    status: CheckStatus,
    message: str,
    **details,
) -> AcceptanceCheck:
    return AcceptanceCheck(
        name=name,
        status=status,
        message=message,
        details=details,
    )


# ============================================================
# STORAGE
# ============================================================


def check_storage() -> AcceptanceCheck:
    paths = [
        Path("storage"),
        Path("storage/orchestration"),
        Path("storage/canonical"),
        Path("storage/bronze"),
    ]

    failures = []

    for path in paths:
        try:
            path.mkdir(
                parents=True,
                exist_ok=True,
            )

            if not os.access(
                path,
                os.W_OK,
            ):
                failures.append(
                    str(path)
                )

        except Exception:
            failures.append(
                str(path)
            )

    if failures:
        return _check(
            "storage_writable",
            "FAIL",
            "One or more storage paths are not writable.",
            paths=failures,
        )

    return _check(
        "storage_writable",
        "PASS",
        "Required storage paths are writable.",
    )


# ============================================================
# POSTGRESQL
# ============================================================


def _db_connect():
    import psycopg

    dsn = os.getenv(
        "HYDRO_DWH_URL",
        "postgresql://hydro:hydro@localhost:5433/hydro_dwh",
    )

    return psycopg.connect(
        dsn,
        connect_timeout=5,
    )


def check_postgres() -> AcceptanceCheck:
    try:
        with _db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1"
                )

                value = cur.fetchone()[0]

        if value != 1:
            raise RuntimeError(
                "Unexpected SELECT 1 result"
            )

        return _check(
            "postgres_reachable",
            "PASS",
            "PostgreSQL DWH is reachable.",
        )

    except Exception as exc:
        return _check(
            "postgres_reachable",
            "FAIL",
            "PostgreSQL DWH is not reachable.",
            error=(
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        )


def check_dwh_orphan_provenance() -> AcceptanceCheck:
    sql = """
    SELECT COUNT(*)
    FROM fact_provenance p
    LEFT JOIN fact_observation o
      ON o.canonical_fact_id = p.canonical_fact_id
    WHERE o.canonical_fact_id IS NULL
    """

    try:
        with _db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                count = int(
                    cur.fetchone()[0]
                )

        if count:
            return _check(
                "dwh_orphan_provenance",
                "FAIL",
                f"Found {count} orphan provenance rows.",
                count=count,
            )

        return _check(
            "dwh_orphan_provenance",
            "PASS",
            "No orphan provenance rows found.",
            count=0,
        )

    except Exception as exc:
        return _check(
            "dwh_orphan_provenance",
            "FAIL",
            "Could not validate provenance integrity.",
            error=(
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        )


def check_duplicate_current_observations() -> AcceptanceCheck:
    """
    Conservative duplicate detector.

    It only runs when the columns necessary for the
    current-version uniqueness check exist.
    """

    try:
        with _db_connect() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_name = 'fact_observation'
                """)

                columns = {
                    row[0]
                    for row in cur.fetchall()
                }

                required = {
                    "entity_id",
                    "parameter_id",
                    "observation_date",
                    "value_numeric",
                }

                if not required.issubset(
                    columns
                ):
                    return _check(
                        "duplicate_current_observations",
                        "WARN",
                        "Duplicate check skipped because the "
                        "required observation columns are not "
                        "available in this schema.",
                        available_columns=sorted(
                            columns
                        ),
                    )

                current_filter = ""

                if "is_current" in columns:
                    current_filter = (
                        "WHERE COALESCE(is_current, TRUE) = TRUE"
                    )

                sql = f"""
                    SELECT COUNT(*)
                    FROM (
                        SELECT
                            entity_id,
                            parameter_id,
                            observation_date,
                            value_numeric,
                            COUNT(*) AS c
                        FROM fact_observation
                        {current_filter}
                        GROUP BY
                            entity_id,
                            parameter_id,
                            observation_date,
                            value_numeric
                        HAVING COUNT(*) > 1
                    ) x
                """

                cur.execute(sql)

                count = int(
                    cur.fetchone()[0]
                )

        if count:
            return _check(
                "duplicate_current_observations",
                "FAIL",
                f"Found {count} duplicate observation groups.",
                count=count,
            )

        return _check(
            "duplicate_current_observations",
            "PASS",
            "No duplicate current observation groups found.",
            count=0,
        )

    except Exception as exc:
        return _check(
            "duplicate_current_observations",
            "FAIL",
            "Could not validate observation uniqueness.",
            error=(
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        )


# ============================================================
# GRAPHDB
# ============================================================


def check_graphdb() -> AcceptanceCheck:
    """
    Validate the actual GraphDB SPARQL repository endpoint.

    A plain GET against /repositories/<repo> is not a reliable
    health check because GraphDB may reject it depending on the
    requested representation.

    Use a minimal SPARQL ASK query instead.
    """

    import urllib.parse

    url = os.getenv(
        "GRAPHDB_REPOSITORY_URL",
        "http://localhost:7201/repositories/hydro-kg",
    )

    body = urllib.parse.urlencode(
        {
            "query": "ASK { ?s ?p ?o }"
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Accept": "application/sparql-results+json",
            "Content-Type": (
                "application/x-www-form-urlencoded"
            ),
        },
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=5,
        ) as response:
            status = response.status

            payload = json.loads(
                response.read().decode(
                    "utf-8",
                    errors="replace",
                )
            )

        if status != 200:
            return _check(
                "graphdb_reachable",
                "FAIL",
                "GraphDB SPARQL endpoint returned "
                "an unexpected HTTP status.",
                http_http_status=status,
            )

        if "boolean" not in payload:
            return _check(
                "graphdb_reachable",
                "FAIL",
                "GraphDB responded but did not return "
                "a valid SPARQL ASK result.",
                response=payload,
            )

        return _check(
            "graphdb_reachable",
            "PASS",
            "GraphDB SPARQL repository is reachable.",
            http_status=status,
            ask_result=bool(
                payload["boolean"]
            ),
        )

    except Exception as exc:
        return _check(
            "graphdb_reachable",
            "FAIL",
            "GraphDB SPARQL repository is not reachable.",
            error=(
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        )


# ============================================================
# CANONICAL SEMANTIC STORES
# ============================================================


def _read_jsonl(
    path: Path,
) -> list[dict]:
    if not path.exists():
        return []

    records = []

    for line in path.read_text(
        encoding="utf-8"
    ).splitlines():
        line = line.strip()

        if not line:
            continue

        records.append(
            json.loads(line)
        )

    return records


def check_semantic_stores() -> AcceptanceCheck:
    relations_path = Path(
        "storage/canonical/semantic/relations.jsonl"
    )

    assertions_path = Path(
        "storage/canonical/semantic/assertions.jsonl"
    )

    try:
        relations = _read_jsonl(
            relations_path
        )

        assertions = _read_jsonl(
            assertions_path
        )

        relation_ids = {
            row.get("relation_id")
            for row in relations
            if row.get("relation_id")
        }

        orphan_assertions = [
            row
            for row in assertions
            if row.get("relation_id")
            not in relation_ids
        ]

        if orphan_assertions:
            return _check(
                "semantic_store_integrity",
                "FAIL",
                "Canonical assertions reference missing relations.",
                relations=len(relations),
                assertions=len(assertions),
                orphan_assertions=len(
                    orphan_assertions
                ),
            )

        return _check(
            "semantic_store_integrity",
            "PASS",
            "Canonical relation/assertion stores are internally consistent.",
            relations=len(relations),
            assertions=len(assertions),
        )

    except Exception as exc:
        return _check(
            "semantic_store_integrity",
            "FAIL",
            "Could not validate canonical semantic stores.",
            error=(
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        )


# ============================================================
# ORCHESTRATION HISTORY
# ============================================================


def check_latest_run() -> AcceptanceCheck:
    path = Path(
        "storage/orchestration/latest.json"
    )

    if not path.exists():
        return _check(
            "latest_run",
            "WARN",
            "No orchestration latest.json exists yet.",
        )

    try:
        payload = json.loads(
            path.read_text(
                encoding="utf-8"
            )
        )

        failed = int(
            payload.get(
                "failed",
                0,
            )
            or 0
        )

        succeeded = int(
            payload.get(
                "succeeded",
                0,
            )
            or 0
        )

        run_id = payload.get(
            "run_id"
        )

        if failed > 0:
            return _check(
                "latest_run",
                "FAIL",
                "Latest orchestration run contains failed stages.",
                run_id=run_id,
                succeeded=succeeded,
                failed=failed,
            )

        return _check(
            "latest_run",
            "PASS",
            "Latest orchestration run completed without failed stages.",
            run_id=run_id,
            succeeded=succeeded,
            failed=failed,
        )

    except Exception as exc:
        return _check(
            "latest_run",
            "FAIL",
            "Could not parse latest orchestration report.",
            error=(
                f"{type(exc).__name__}: "
                f"{exc}"
            ),
        )


# ============================================================
# RUNNER
# ============================================================


def run_acceptance() -> AcceptanceResult:
    checks = [
        check_storage(),
        check_postgres(),
        check_dwh_orphan_provenance(),
        check_duplicate_current_observations(),
        check_graphdb(),
        check_semantic_stores(),
        check_latest_run(),
    ]

    result = AcceptanceResult(
        checks=checks
    )

    result.passed = sum(
        1
        for x in checks
        if x.status == "PASS"
    )

    result.warned = sum(
        1
        for x in checks
        if x.status == "WARN"
    )

    result.failed = sum(
        1
        for x in checks
        if x.status == "FAIL"
    )

    return result


def result_to_dict(
    result: AcceptanceResult,
) -> dict:
    return {
        "passed": result.passed,
        "warned": result.warned,
        "failed": result.failed,
        "healthy": result.healthy,
        "checks": [
            asdict(x)
            for x in result.checks
        ],
    }
