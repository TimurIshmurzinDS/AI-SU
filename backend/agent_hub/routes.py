from __future__ import annotations

import json

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
)

from backend.auth.dependencies import get_current_user, require_platform_admin
from backend.auth.models import User
from backend.database.db import get_db
from backend.llm.service import resolve_user_runtime
from sqlalchemy.orm import Session

from .db import (
    create_thread,
    delete_report,
    delete_thread,
    get_report,
    get_thread,
    list_reports,
    list_runs,
    list_threads,
    set_thread_title_if_default,
    update_schedule,
    update_thread_title,
)
from .decision import create_decision_report
from .digest import create_data_digest_report
from .providers import provider_status
from .runner import run_ingestion_cycle
from .scheduler import (
    reschedule_agent_scheduler,
    schedule_with_runtime,
    validate_schedule,
)
from .schemas import (
    DecisionRequest,
    DigestRequest,
    ScheduleUpdate,
    ThreadCreate,
    ThreadUpdate,
)


router = APIRouter(
    prefix="/api/agent-hub",
    tags=["AI Agent Hub"],
)


def _fallback_thread_title(
    question: str,
) -> str:
    value = " ".join(
        str(question or "")
        .strip()
        .split()
    )

    if not value:
        return "New chat"

    for separator in (
        "?",
        "!",
        ";",
    ):
        if separator in value:
            first = value.split(
                separator,
                1,
            )[0].strip()

            if len(first) >= 8:
                value = first
                break

    if len(value) <= 74:
        return value

    clipped = value[:74]
    last_space = clipped.rfind(" ")

    if last_space >= 45:
        clipped = clipped[:last_space]

    return clipped.rstrip(
        " ,.:;-"
    ) + "…"


def _thread_title_from_report(
    report: dict,
    question: str,
) -> str:
    content = report.get(
        "content_json"
    ) or {}

    if isinstance(
        content,
        str,
    ):
        try:
            content = json.loads(
                content
            )
        except Exception:
            content = {}

    demand = (
        content.get(
            "demand"
        )
        if isinstance(
            content,
            dict,
        )
        else {}
    ) or {}

    candidate = (
        demand.get(
            "chat_title"
        )
        if isinstance(
            demand,
            dict,
        )
        else None
    )

    if isinstance(
        candidate,
        str,
    ):
        candidate = (
            " ".join(
                candidate
                .strip()
                .split()
            )
            .strip(
                "\"'“”«»"
            )
        )

        if 3 <= len(
            candidate
        ) <= 100:
            return candidate

    return _fallback_thread_title(
        question
    )


def _thread_or_404(
    thread_id: int,
    current_user: User,
):
    item = get_thread(
        thread_id,
        user_id=current_user.id,
    )

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Chat not found",
        )

    return item


@router.get("/status")
def status(
    current_user: User = Depends(
        get_current_user
    ),
):
    return provider_status()


# ---------------------------------------------------------------------------
# Persistent chat threads
# ---------------------------------------------------------------------------

@router.get("/threads")
def threads(
    limit: int = Query(
        default=100,
        ge=1,
        le=200,
    ),
    current_user: User = Depends(
        get_current_user
    ),
):
    return list_threads(
        user_id=current_user.id,
        limit=limit,
    )


@router.post("/threads")
def create_chat(
    payload: ThreadCreate,
    current_user: User = Depends(
        get_current_user
    ),
):
    return create_thread(
        user_id=current_user.id,
        title=payload.title or "Новый чат",
    )


@router.patch("/threads/{thread_id}")
def rename_chat(
    thread_id: int,
    payload: ThreadUpdate,
    current_user: User = Depends(
        get_current_user
    ),
):
    _thread_or_404(
        thread_id,
        current_user,
    )

    item = update_thread_title(
        thread_id,
        user_id=current_user.id,
        title=payload.title,
    )

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Chat not found",
        )

    return item


@router.delete("/threads/{thread_id}")
def remove_chat(
    thread_id: int,
    current_user: User = Depends(
        get_current_user
    ),
):
    _thread_or_404(
        thread_id,
        current_user,
    )

    ok = delete_thread(
        thread_id,
        user_id=current_user.id,
    )

    if not ok:
        raise HTTPException(
            status_code=404,
            detail="Chat not found",
        )

    return {
        "ok": True,
        "thread_id": thread_id,
        "reports_preserved": True,
    }


@router.get("/threads/{thread_id}/reports")
def chat_reports(
    thread_id: int,
    limit: int = Query(
        default=200,
        ge=1,
        le=500,
    ),
    current_user: User = Depends(
        get_current_user
    ),
):
    _thread_or_404(
        thread_id,
        current_user,
    )

    return list_reports(
        thread_id=thread_id,
        limit=limit,
        user_id=current_user.id,
    )


# ---------------------------------------------------------------------------
# Independent report library
# ---------------------------------------------------------------------------

@router.get("/reports")
def reports(
    report_type: str | None = Query(
        default=None
    ),
    limit: int = Query(
        default=200,
        ge=1,
        le=500,
    ),
    current_user: User = Depends(
        get_current_user
    ),
):
    if report_type not in {
        None,
        "decision",
        "data_digest",
        "ingestion",
    }:
        raise HTTPException(
            status_code=400,
            detail="Invalid report_type",
        )

    return list_reports(
        report_type=report_type,
        limit=limit,
        user_id=current_user.id,
    )


@router.get("/reports/{report_id}")
def report(
    report_id: int,
    current_user: User = Depends(
        get_current_user
    ),
):
    item = get_report(
        report_id,
        user_id=current_user.id,
    )

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found",
        )

    return item


@router.delete("/reports/{report_id}")
def remove_report(
    report_id: int,
    current_user: User = Depends(
        get_current_user
    ),
):
    item = delete_report(
        report_id,
        user_id=current_user.id,
    )

    if item is None:
        raise HTTPException(
            status_code=404,
            detail="Report not found",
        )

    return {
        "ok": True,
        "report_id": report_id,
    }


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------

@router.post("/decision")
def decision(
    payload: DecisionRequest,
    current_user: User = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    if payload.thread_id is None:
        thread = create_thread(
            user_id=current_user.id,
            title="Новый чат",
        )
        thread_id = int(
            thread["id"]
        )
    else:
        _thread_or_404(
            payload.thread_id,
            current_user,
        )
        thread_id = int(
            payload.thread_id
        )

    runtime = None
    if payload.model_provider == "claude":
        try:
            runtime = resolve_user_runtime(db, current_user.id)
            if runtime is not None and getattr(runtime, "provider", None) != "anthropic":
                runtime = None
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="The current user's LLM configuration is invalid.",
            ) from exc

    try:
        item = create_decision_report(
            question=payload.question,
            title=payload.title,
            user_id=current_user.id,
            thread_id=thread_id,
            runtime=runtime,
            synthesis_provider=payload.model_provider,
            water_context=(payload.water_context.model_dump(mode="json") if payload.water_context else None),
        )

        set_thread_title_if_default(
            thread_id,
            user_id=current_user.id,
            title=_thread_title_from_report(
                item,
                payload.question,
            ),
        )

        return item

    except Exception as exc:
        # create_decision_report persists its failed report before re-raising.
        set_thread_title_if_default(
            thread_id,
            user_id=current_user.id,
            title=_fallback_thread_title(
                payload.question
            ),
        )

        raise HTTPException(
            status_code=502,
            detail="Decision pipeline could not complete the request.",
        )


@router.post("/digest")
def digest(
    payload: DigestRequest | None = None,
    current_user: User = Depends(
        get_current_user
    ),
):
    requested_thread_id = (
        payload.thread_id
        if payload is not None
        else None
    )

    if requested_thread_id is None:
        thread = create_thread(
            user_id=current_user.id,
            title="Сводка данных",
        )
        thread_id = int(
            thread["id"]
        )
    else:
        _thread_or_404(
            requested_thread_id,
            current_user,
        )
        thread_id = int(
            requested_thread_id
        )

    item = create_data_digest_report(
        trigger_type="manual",
        user_id=current_user.id,
        thread_id=thread_id,
    )

    set_thread_title_if_default(
        thread_id,
        user_id=current_user.id,
        title="Сводка данных",
    )

    return item


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

@router.get("/schedule")
def schedule(
    current_user: User = Depends(
        require_platform_admin
    ),
):
    return schedule_with_runtime()


@router.patch("/schedule")
def patch_schedule(
    payload: ScheduleUpdate,
    current_user: User = Depends(
        require_platform_admin
    ),
):
    values = payload.model_dump(
        exclude_none=True
    )
    current = schedule_with_runtime()
    candidate = {
        **current,
        **values,
    }

    try:
        validate_schedule(
            candidate
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    update_schedule(
        values
    )

    return reschedule_agent_scheduler()


@router.post("/schedule/run-now")
def run_now(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(
        require_platform_admin
    ),
):
    background_tasks.add_task(
        run_ingestion_cycle,
        "manual",
        current_user.id,
    )

    return {
        "status": "queued",
        "message": (
            "Parser production-run queued. "
            "An ingestion report will record measured store changes after the run."
        ),
    }


@router.get("/runs")
def runs(
    limit: int = Query(
        default=25,
        ge=1,
        le=100,
    ),
    current_user: User = Depends(
        require_platform_admin
    ),
):
    return list_runs(
        limit=limit
    )


@router.get("/ingestion-status")
def ingestion_status(current_user: User = Depends(get_current_user)):
    # The report library is user-visible; parser stdout, paths and commands are not.
    recent = list_runs(limit=1)
    if not recent:
        return {"status": "NEVER_RUN", "run_id": None}
    item = recent[0]
    return {"status": item.get("status"), "run_id": item.get("id"),
            "started_at": item.get("started_at"), "finished_at": item.get("finished_at"),
            "report_id": item.get("report_id")}
