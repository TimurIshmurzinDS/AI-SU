"""Small persistent job registry used by tabular and EO ingestion workers."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .schemas import IngestionJob, IngestionJobCreate, IngestionJobStatus


class IngestionJobService:
    def __init__(self, storage_dir: Path | None = None):
        self._jobs: dict[str, IngestionJob] = {}
        self._lock = threading.RLock()
        self._storage_dir = storage_dir or (
            Path(__file__).resolve().parents[2] / "data" / "processed" / "jobs"
        )
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        self._load()

    @staticmethod
    def now():
        return datetime.now(timezone.utc)

    def _load(self) -> None:
        for path in self._storage_dir.glob("*.json"):
            try:
                job = IngestionJob.model_validate_json(path.read_text(encoding="utf-8"))
                if job.status == IngestionJobStatus.PROCESSING:
                    job.status = IngestionJobStatus.FAILED
                    job.error = "WORKER_RESTARTED_DURING_PROCESSING"
                    job.result = None
                    job.metadata["stage"] = "failed"
                    job.updated_at = self.now()
                self._jobs[job.id] = job
                if job.error == "WORKER_RESTARTED_DURING_PROCESSING":
                    self._save(job)
            except (OSError, ValueError):
                continue

    def _save(self, job: IngestionJob) -> None:
        path = self._storage_dir / f"{job.id}.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(job.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(path)

    def create(self, data: IngestionJobCreate) -> IngestionJob:
        now = self.now()
        job = IngestionJob(
            id=str(uuid4()), user_id=data.user_id, status=IngestionJobStatus.PENDING,
            mode=data.mode, source_type=data.source_type, source_id=data.source_id,
            filename=data.filename, path=data.path, created_at=now, updated_at=now,
            metadata=data.metadata,
        )
        with self._lock:
            self._jobs[job.id] = job
            self._save(job)
        return job

    def get(self, job_id: str, user_id: int | None = None) -> IngestionJob | None:
        job = self._jobs.get(job_id)
        if job is None or (user_id is not None and job.user_id != user_id):
            return None
        return job

    def list(self, user_id: int | None = None) -> list[IngestionJob]:
        return sorted(
            (item for item in self._jobs.values() if user_id is None or item.user_id == user_id),
            key=lambda item: item.created_at, reverse=True,
        )

    def update_status(self, job_id: str, status: IngestionJobStatus) -> IngestionJob:
        with self._lock:
            job = self._jobs[job_id]
            job.status = status
            job.updated_at = self.now()
            self._save(job)
            return job

    def progress(self, job_id: str, *, stage: str, percent: int,
                 details: dict | None = None) -> IngestionJob:
        with self._lock:
            job = self._jobs[job_id]
            job.metadata["stage"] = stage
            job.metadata["progress_percent"] = max(0, min(int(percent), 100))
            if details:
                job.metadata.setdefault("progress_details", {}).update(details)
            job.updated_at = self.now()
            self._save(job)
            return job

    def complete(self, job_id: str, result: dict) -> IngestionJob:
        with self._lock:
            job = self._jobs[job_id]
            job.status = IngestionJobStatus.READY
            job.result = result
            job.error = None
            job.metadata["progress_percent"] = 100
            job.metadata["stage"] = "completed"
            job.updated_at = self.now()
            self._save(job)
            return job

    def fail(self, job_id: str, error: str) -> IngestionJob:
        with self._lock:
            job = self._jobs[job_id]
            job.status = IngestionJobStatus.FAILED
            job.error = str(error)[:500]
            job.metadata["stage"] = "failed"
            job.updated_at = self.now()
            self._save(job)
            return job
