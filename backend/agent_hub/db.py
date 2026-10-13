from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://ai_energy:ai_energy_dev_password"
    "@127.0.0.1:5434/ai_energy"
)

_ENGINE: Engine | None = None


def get_engine() -> Engine:
    global _ENGINE
    if _ENGINE is None:
        database_url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
        if "@localhost:" in database_url:
            database_url = database_url.replace("@localhost:", "@127.0.0.1:")
        _ENGINE = create_engine(
            database_url,
            pool_pre_ping=True,
            future=True,
            connect_args={"connect_timeout": 5},
        )
    return _ENGINE


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def ensure_schema() -> None:
    ddl = """
    CREATE TABLE IF NOT EXISTS agent_threads (
        id BIGSERIAL PRIMARY KEY,
        title TEXT NOT NULL DEFAULT 'Новый чат',
        created_by_user_id BIGINT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        deleted_at TIMESTAMPTZ
    );

    CREATE INDEX IF NOT EXISTS ix_agent_threads_updated_at
        ON agent_threads (updated_at DESC);

    CREATE TABLE IF NOT EXISTS agent_reports (
        id BIGSERIAL PRIMARY KEY,
        report_type VARCHAR(32) NOT NULL,
        title TEXT NOT NULL,
        summary TEXT,
        content_markdown TEXT NOT NULL,
        content_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        period_start TIMESTAMPTZ,
        period_end TIMESTAMPTZ,
        generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        agent_name VARCHAR(128) NOT NULL,
        provider VARCHAR(64) NOT NULL,
        model VARCHAR(255),
        trigger_type VARCHAR(32) NOT NULL,
        status VARCHAR(32) NOT NULL DEFAULT 'completed',
        source_refs_json JSONB NOT NULL DEFAULT '[]'::jsonb,
        metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_by_user_id BIGINT,
        error TEXT
    );

    ALTER TABLE agent_reports
        ADD COLUMN IF NOT EXISTS thread_id BIGINT;

    ALTER TABLE agent_reports
        ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;

    CREATE INDEX IF NOT EXISTS ix_agent_reports_generated_at
        ON agent_reports (generated_at DESC);

    CREATE INDEX IF NOT EXISTS ix_agent_reports_type_generated
        ON agent_reports (report_type, generated_at DESC);

    CREATE INDEX IF NOT EXISTS ix_agent_reports_thread_generated
        ON agent_reports (thread_id, generated_at);

    CREATE TABLE IF NOT EXISTS automation_schedule (
        id SMALLINT PRIMARY KEY CHECK (id = 1),
        enabled BOOLEAN NOT NULL DEFAULT TRUE,
        frequency VARCHAR(32) NOT NULL DEFAULT 'weekly',
        interval_value INTEGER NOT NULL DEFAULT 1,
        weekday SMALLINT NOT NULL DEFAULT 0,
        run_time TIME NOT NULL DEFAULT '03:00',
        timezone VARCHAR(128) NOT NULL DEFAULT 'Asia/Almaty',
        parser_mode VARCHAR(32) NOT NULL DEFAULT 'changed_only',
        last_started_at TIMESTAMPTZ,
        last_success_at TIMESTAMPTZ,
        last_failed_at TIMESTAMPTZ,
        next_run_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    INSERT INTO automation_schedule (id)
    VALUES (1)
    ON CONFLICT (id) DO NOTHING;

    CREATE TABLE IF NOT EXISTS automation_runs (
        id BIGSERIAL PRIMARY KEY,
        trigger_type VARCHAR(32) NOT NULL,
        status VARCHAR(32) NOT NULL,
        command TEXT,
        started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        finished_at TIMESTAMPTZ,
        returncode INTEGER,
        stdout_tail TEXT,
        stderr_tail TEXT,
        report_id BIGINT,
        metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        error TEXT
    );

    CREATE INDEX IF NOT EXISTS ix_automation_runs_started_at
        ON automation_runs (started_at DESC);
    """

    with get_engine().begin() as conn:
        for statement in [
            value.strip()
            for value in ddl.split(";")
            if value.strip()
        ]:
            conn.execute(text(statement))


# ---------------------------------------------------------------------------
# Chat threads
# ---------------------------------------------------------------------------

def create_thread(
    *,
    user_id: int | None,
    title: str = "Новый чат",
) -> dict[str, Any]:
    ensure_schema()
    safe_title = (title or "Новый чат").strip()[:180] or "Новый чат"

    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                """
                INSERT INTO agent_threads (
                    title,
                    created_by_user_id
                )
                VALUES (
                    :title,
                    :user_id
                )
                RETURNING *
                """
            ),
            {
                "title": safe_title,
                "user_id": user_id,
            },
        ).mappings().one()

    return dict(row)


def get_thread(
    thread_id: int,
    *,
    user_id: int | None = None,
    include_deleted: bool = False,
) -> dict[str, Any] | None:
    ensure_schema()

    where = [
        "id = :id",
    ]
    params: dict[str, Any] = {
        "id": int(thread_id),
    }

    if not include_deleted:
        where.append("deleted_at IS NULL")

    if user_id is not None:
        where.append("created_by_user_id = :user_id")
        params["user_id"] = int(user_id)

    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                f"""
                SELECT *
                FROM agent_threads
                WHERE {' AND '.join(where)}
                """
            ),
            params,
        ).mappings().first()

    return dict(row) if row else None


def list_threads(
    *,
    user_id: int | None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    ensure_schema()
    limit = max(1, min(int(limit), 200))

    where = [
        "t.deleted_at IS NULL",
    ]
    params: dict[str, Any] = {
        "limit": limit,
    }

    if user_id is not None:
        where.append(
            "t.created_by_user_id = :user_id"
        )
        params["user_id"] = int(user_id)

    stmt = text(
        f"""
        SELECT
            t.*,
            COUNT(r.id) FILTER (
                WHERE r.deleted_at IS NULL
            ) AS report_count,
            MAX(r.generated_at) FILTER (
                WHERE r.deleted_at IS NULL
            ) AS last_report_at
        FROM agent_threads t
        LEFT JOIN agent_reports r
          ON r.thread_id = t.id
        WHERE {' AND '.join(where)}
        GROUP BY t.id
        ORDER BY
            COALESCE(
                MAX(r.generated_at) FILTER (
                    WHERE r.deleted_at IS NULL
                ),
                t.updated_at
            ) DESC,
            t.id DESC
        LIMIT :limit
        """
    )

    with get_engine().connect() as conn:
        return [
            dict(row)
            for row in conn.execute(
                stmt,
                params,
            ).mappings()
        ]


def update_thread_title(
    thread_id: int,
    *,
    user_id: int | None,
    title: str,
) -> dict[str, Any] | None:
    ensure_schema()
    safe_title = (title or "").strip()[:180]

    if not safe_title:
        return get_thread(
            thread_id,
            user_id=user_id,
        )

    params: dict[str, Any] = {
        "id": int(thread_id),
        "title": safe_title,
    }

    where = [
        "id = :id",
        "deleted_at IS NULL",
    ]

    if user_id is not None:
        where.append(
            "created_by_user_id = :user_id"
        )
        params["user_id"] = int(user_id)

    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                f"""
                UPDATE agent_threads
                SET
                    title = :title,
                    updated_at = NOW()
                WHERE {' AND '.join(where)}
                RETURNING *
                """
            ),
            params,
        ).mappings().first()

    return dict(row) if row else None


def set_thread_title_if_default(
    thread_id: int,
    *,
    user_id: int | None,
    title: str,
) -> None:
    ensure_schema()
    safe_title = (title or "").strip().replace("\n", " ")[:100]

    if not safe_title:
        return

    params: dict[str, Any] = {
        "id": int(thread_id),
        "title": safe_title,
    }

    where = [
        "id = :id",
        "deleted_at IS NULL",
        "(title = '' OR title IN ('Новый чат', 'Сводка данных', 'Жаңа чат', 'Деректер қорытындысы', 'New chat', 'Data digest'))",
    ]

    if user_id is not None:
        where.append(
            "created_by_user_id = :user_id"
        )
        params["user_id"] = int(user_id)

    with get_engine().begin() as conn:
        conn.execute(
            text(
                f"""
                UPDATE agent_threads
                SET
                    title = :title,
                    updated_at = NOW()
                WHERE {' AND '.join(where)}
                """
            ),
            params,
        )


def touch_thread(thread_id: int | None) -> None:
    if thread_id is None:
        return

    ensure_schema()

    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                UPDATE agent_threads
                SET updated_at = NOW()
                WHERE id = :id
                  AND deleted_at IS NULL
                """
            ),
            {
                "id": int(thread_id),
            },
        )


def delete_thread(
    thread_id: int,
    *,
    user_id: int | None,
) -> bool:
    """
    Soft-delete only the chat thread.

    Reports are intentionally preserved. They remain available in the
    independent report library, which is exactly the UX contract requested
    for closing/removing chats without losing analytical reports.
    """
    ensure_schema()

    params: dict[str, Any] = {
        "id": int(thread_id),
    }

    where = [
        "id = :id",
        "deleted_at IS NULL",
    ]

    if user_id is not None:
        where.append(
            "created_by_user_id = :user_id"
        )
        params["user_id"] = int(user_id)

    with get_engine().begin() as conn:
        result = conn.execute(
            text(
                f"""
                UPDATE agent_threads
                SET
                    deleted_at = NOW(),
                    updated_at = NOW()
                WHERE {' AND '.join(where)}
                """
            ),
            params,
        )

    return bool(result.rowcount)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def insert_report(
    *,
    report_type: str,
    title: str,
    summary: str | None,
    content_markdown: str,
    content_json: dict[str, Any] | None,
    agent_name: str,
    provider: str,
    model: str | None,
    trigger_type: str,
    status: str = "completed",
    source_refs: list[Any] | None = None,
    metrics: dict[str, Any] | None = None,
    created_by_user_id: int | None = None,
    period_start: Any = None,
    period_end: Any = None,
    error: str | None = None,
    thread_id: int | None = None,
) -> dict[str, Any]:
    ensure_schema()

    sql = text(
        """
        INSERT INTO agent_reports (
            report_type,
            title,
            summary,
            content_markdown,
            content_json,
            period_start,
            period_end,
            agent_name,
            provider,
            model,
            trigger_type,
            status,
            source_refs_json,
            metrics_json,
            created_by_user_id,
            error,
            thread_id
        )
        VALUES (
            :report_type,
            :title,
            :summary,
            :content_markdown,
            CAST(:content_json AS jsonb),
            :period_start,
            :period_end,
            :agent_name,
            :provider,
            :model,
            :trigger_type,
            :status,
            CAST(:source_refs_json AS jsonb),
            CAST(:metrics_json AS jsonb),
            :created_by_user_id,
            :error,
            :thread_id
        )
        RETURNING *
        """
    )

    params = {
        "report_type": report_type,
        "title": title,
        "summary": summary,
        "content_markdown": content_markdown,
        "content_json": _json(content_json or {}),
        "period_start": period_start,
        "period_end": period_end,
        "agent_name": agent_name,
        "provider": provider,
        "model": model,
        "trigger_type": trigger_type,
        "status": status,
        "source_refs_json": _json(source_refs or []),
        "metrics_json": _json(metrics or {}),
        "created_by_user_id": created_by_user_id,
        "error": error,
        "thread_id": thread_id,
    }

    with get_engine().begin() as conn:
        row = conn.execute(
            sql,
            params,
        ).mappings().one()

        if thread_id is not None:
            conn.execute(
                text(
                    """
                    UPDATE agent_threads
                    SET updated_at = NOW()
                    WHERE id = :thread_id
                      AND deleted_at IS NULL
                    """
                ),
                {
                    "thread_id": int(thread_id),
                },
            )

    return dict(row)


def list_reports(
    *,
    report_type: str | None = None,
    limit: int = 50,
    thread_id: int | None = None,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    ensure_schema()
    limit = max(1, min(int(limit), 500))

    where = [
        "deleted_at IS NULL",
    ]

    params: dict[str, Any] = {
        "limit": limit,
    }

    if report_type:
        where.append(
            "report_type = :report_type"
        )
        params["report_type"] = report_type

    if thread_id is not None:
        where.append(
            "thread_id = :thread_id"
        )
        params["thread_id"] = int(thread_id)

    if user_id is not None:
        if thread_id is None:
            where.append("(created_by_user_id = :user_id OR (created_by_user_id IS NULL AND report_type IN ('ingestion', 'data_digest')))")
        else:
            where.append("created_by_user_id = :user_id")
        params["user_id"] = int(user_id)

    order = (
        "generated_at ASC, id ASC"
        if thread_id is not None
        else "generated_at DESC, id DESC"
    )

    with get_engine().connect() as conn:
        return [
            dict(row)
            for row in conn.execute(
                text(
                    f"""
                    SELECT *
                    FROM agent_reports
                    WHERE {' AND '.join(where)}
                    ORDER BY {order}
                    LIMIT :limit
                    """
                ),
                params,
            ).mappings()
        ]


def get_report(
    report_id: int,
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    ensure_schema()

    where = [
        "id = :id",
        "deleted_at IS NULL",
    ]

    params: dict[str, Any] = {
        "id": int(report_id),
    }

    if user_id is not None:
        where.append("(created_by_user_id = :user_id OR (created_by_user_id IS NULL AND report_type IN ('ingestion', 'data_digest')))")
        params["user_id"] = int(user_id)

    with get_engine().connect() as conn:
        row = conn.execute(
            text(
                f"""
                SELECT *
                FROM agent_reports
                WHERE {' AND '.join(where)}
                """
            ),
            params,
        ).mappings().first()

    return dict(row) if row else None


def delete_report(
    report_id: int,
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    """
    Soft delete. This keeps audit/recovery possible while removing the report
    from normal chat/report-library queries.
    """
    ensure_schema()

    where = [
        "id = :id",
        "deleted_at IS NULL",
    ]

    params: dict[str, Any] = {
        "id": int(report_id),
    }

    if user_id is not None:
        where.append(
            "created_by_user_id = :user_id"
        )
        params["user_id"] = int(user_id)

    with get_engine().begin() as conn:
        row = conn.execute(
            text(
                f"""
                UPDATE agent_reports
                SET deleted_at = NOW()
                WHERE {' AND '.join(where)}
                RETURNING *
                """
            ),
            params,
        ).mappings().first()

        if row and row.get("thread_id") is not None:
            conn.execute(
                text(
                    """
                    UPDATE agent_threads
                    SET updated_at = NOW()
                    WHERE id = :thread_id
                    """
                ),
                {
                    "thread_id": int(
                        row["thread_id"]
                    ),
                },
            )

    return dict(row) if row else None


def recent_report_context(limit: int = 5) -> list[dict[str, Any]]:
    rows = list_reports(
        limit=max(
            1,
            min(limit, 20),
        )
    )

    return [
        {
            "id": row["id"],
            "report_type": row["report_type"],
            "title": row["title"],
            "summary": row.get("summary"),
            "generated_at": row.get("generated_at"),
            "provider": row.get("provider"),
            "model": row.get("model"),
            "status": row.get("status"),
        }
        for row in rows
    ]

SCHEDULE_COLUMNS = {
    "enabled",
    "frequency",
    "interval_value",
    "weekday",
    "run_time",
    "timezone",
    "parser_mode",
}


def get_schedule() -> dict[str, Any]:
    ensure_schema()
    with get_engine().connect() as conn:
        row = conn.execute(
            text("SELECT * FROM automation_schedule WHERE id = 1")
        ).mappings().one()
        return dict(row)


def update_schedule(values: dict[str, Any]) -> dict[str, Any]:
    ensure_schema()
    clean = {k: v for k, v in values.items() if k in SCHEDULE_COLUMNS}
    if clean:
        assignments = ", ".join(f"{key} = :{key}" for key in clean)
        stmt = text(
            f"""
            UPDATE automation_schedule
            SET {assignments}, updated_at = NOW()
            WHERE id = 1
            """
        )
        with get_engine().begin() as conn:
            conn.execute(stmt, clean)
    return get_schedule()


def set_next_run(value: Any) -> None:
    ensure_schema()
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                UPDATE automation_schedule
                SET next_run_at = :value, updated_at = NOW()
                WHERE id = 1
                """
            ),
            {"value": value},
        )


def mark_schedule_started() -> None:
    ensure_schema()
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                UPDATE automation_schedule
                SET last_started_at = NOW(), updated_at = NOW()
                WHERE id = 1
                """
            )
        )


def mark_schedule_success() -> None:
    ensure_schema()
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                UPDATE automation_schedule
                SET last_success_at = NOW(), updated_at = NOW()
                WHERE id = 1
                """
            )
        )


def mark_schedule_failed() -> None:
    ensure_schema()
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                UPDATE automation_schedule
                SET last_failed_at = NOW(), updated_at = NOW()
                WHERE id = 1
                """
            )
        )


def create_run(trigger_type: str, command: str) -> int:
    ensure_schema()
    with get_engine().begin() as conn:
        return int(
            conn.execute(
                text(
                    """
                    INSERT INTO automation_runs (
                        trigger_type, status, command
                    )
                    VALUES (:trigger_type, 'running', :command)
                    RETURNING id
                    """
                ),
                {"trigger_type": trigger_type, "command": command},
            ).scalar_one()
        )


def finish_run(
    run_id: int,
    *,
    status: str,
    returncode: int | None = None,
    stdout_tail: str | None = None,
    stderr_tail: str | None = None,
    report_id: int | None = None,
    metrics: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    ensure_schema()
    with get_engine().begin() as conn:
        conn.execute(
            text(
                """
                UPDATE automation_runs
                SET status = :status,
                    finished_at = NOW(),
                    returncode = :returncode,
                    stdout_tail = :stdout_tail,
                    stderr_tail = :stderr_tail,
                    report_id = :report_id,
                    metrics_json = CAST(:metrics_json AS jsonb),
                    error = :error
                WHERE id = :id
                """
            ),
            {
                "id": int(run_id),
                "status": status,
                "returncode": returncode,
                "stdout_tail": stdout_tail,
                "stderr_tail": stderr_tail,
                "report_id": report_id,
                "metrics_json": _json(metrics or {}),
                "error": error,
            },
        )


def list_runs(limit: int = 25) -> list[dict[str, Any]]:
    ensure_schema()
    limit = max(1, min(int(limit), 100))
    with get_engine().connect() as conn:
        return [
            dict(row)
            for row in conn.execute(
                text(
                    """
                    SELECT * FROM automation_runs
                    ORDER BY started_at DESC
                    LIMIT :limit
                    """
                ),
                {"limit": limit},
            ).mappings()
        ]
