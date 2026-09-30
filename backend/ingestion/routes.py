from __future__ import annotations

from pathlib import Path
from shutil import copyfileobj
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)

from backend.auth.dependencies import get_current_user, require_platform_admin
from backend.auth.models import User

from .jobs.schemas import (
    IngestionJobCreate,
    IngestionMode,
)

from .jobs.service import (
    IngestionJobService,
)

from .jobs.worker import (
    IngestionWorker,
)


router = APIRouter(
    prefix="/api/ingestion",
    tags=["ingestion"],
)


DATA_DIR = (
    Path(__file__)
    .resolve()
    .parent
    .parent
    / "data"
)

INCOMING_DIR = (
    DATA_DIR
    / "incoming"
)

INCOMING_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


jobs = (
    IngestionJobService()
)

worker = (
    IngestionWorker(
        jobs
    )
)


# ============================================================
# Health
# ============================================================

@router.get(
    "/health"
)
def ingestion_health():
    return {
        "status": "ok",
        "service":
            "knowledge-ingestion",
    }


# ============================================================
# Upload file manually
# ============================================================

@router.post(
    "/upload"
)
def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(require_platform_admin),
):

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required",
        )

    extension = (
        Path(
            file.filename
        )
        .suffix
        .lower()
    )

    supported = {
        ".pdf",
        ".csv",
        ".xlsx",
        ".xls",
        ".json",
    }

    if extension not in supported:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file "
                f"type: {extension}"
            ),
        )

    original_name = Path(file.filename).name
    stored_name = (
        f"{uuid4().hex}_"
        f"{original_name}"
    )

    user_incoming_dir = INCOMING_DIR / str(current_user.id)
    user_incoming_dir.mkdir(parents=True, exist_ok=True)
    destination = (
        user_incoming_dir
        / stored_name
    )

    with destination.open(
        "wb"
    ) as buffer:
        copyfileobj(
            file.file,
            buffer,
        )

    job = jobs.create(
        IngestionJobCreate(
            user_id=current_user.id,
            source_type="file",
            mode=(
                IngestionMode.MANUAL
            ),
            filename=original_name,
            path=str(destination),
            metadata={
                "stored_name":
                    stored_name,
            },
        )
    )

    return job


# ============================================================
# Structured event input
# ============================================================

@router.post(
    "/events"
)
def ingest_event(
    payload: dict,
    current_user: User = Depends(require_platform_admin),
):

    job = jobs.create(
        IngestionJobCreate(
            user_id=current_user.id,
            source_type="event",
            mode=(
                IngestionMode.AUTOMATIC
            ),
        )
    )

    return worker.process(
        job,
        payload=payload,
    )


# ============================================================
# Jobs
# ============================================================

@router.get(
    "/jobs"
)
def list_jobs(current_user: User = Depends(get_current_user)):
    return jobs.list(user_id=current_user.id)


@router.get(
    "/jobs/{job_id}"
)
def get_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
):
    job = jobs.get(
        job_id,
        user_id=current_user.id,
    )

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return job


# ============================================================
# Explicit processing
# ============================================================

@router.post(
    "/jobs/{job_id}/process"
)
def process_job(
    job_id: str,
    current_user: User = Depends(require_platform_admin),
):
    job = jobs.get(
        job_id,
        user_id=current_user.id,
    )

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return worker.process(
        job
    )
