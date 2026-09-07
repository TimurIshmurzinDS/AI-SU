from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from .schemas import (
    IngestionJob,
    IngestionJobCreate,
    IngestionJobStatus,
)


class IngestionJobService:
    """
    Temporary in-memory job service.

    Later:
    PostgreSQL-backed storage.
    """

    def __init__(self):
        self._jobs: dict[
            str,
            IngestionJob,
        ] = {}

    @staticmethod
    def now():
        return datetime.now(
            timezone.utc
        )

    def create(
        self,
        data: IngestionJobCreate,
    ) -> IngestionJob:

        now = self.now()

        job = IngestionJob(
            id=str(uuid4()),
            user_id=data.user_id,
            status=(
                IngestionJobStatus.PENDING
            ),
            mode=data.mode,
            source_type=data.source_type,
            source_id=data.source_id,
            filename=data.filename,
            path=data.path,
            created_at=now,
            updated_at=now,
            metadata=data.metadata,
        )

        self._jobs[job.id] = job

        return job

    def get(
        self,
        job_id: str,
        user_id: int | None = None,
    ) -> IngestionJob | None:
        job = self._jobs.get(job_id)
        if job is None or (user_id is not None and job.user_id != user_id):
            return None
        return job

    def list(
        self,
        user_id: int | None = None,
    ) -> list[IngestionJob]:
        return sorted(
            (
                item for item in self._jobs.values()
                if user_id is None or item.user_id == user_id
            ),
            key=lambda item:
                item.created_at,
            reverse=True,
        )

    def update_status(
        self,
        job_id: str,
        status: IngestionJobStatus,
    ) -> IngestionJob:

        job = self._jobs[job_id]

        job.status = status
        job.updated_at = self.now()

        self._jobs[job_id] = job

        return job

    def complete(
        self,
        job_id: str,
        result: dict,
    ) -> IngestionJob:

        job = self._jobs[job_id]

        job.status = (
            IngestionJobStatus.READY
        )

        job.result = result

        job.updated_at = self.now()

        self._jobs[job_id] = job

        return job

    def fail(
        self,
        job_id: str,
        error: str,
    ) -> IngestionJob:

        job = self._jobs[job_id]

        job.status = (
            IngestionJobStatus.FAILED
        )

        job.error = error

        job.updated_at = self.now()

        self._jobs[job_id] = job

        return job
