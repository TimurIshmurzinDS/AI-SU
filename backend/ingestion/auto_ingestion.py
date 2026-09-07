from __future__ import annotations

from pathlib import Path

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

from .sources.file_source import (
    FileSource,
)


class AutoIngestionService:
    """
    Automatic ingestion entry point.

    It does NOT run forever by itself.

    Scheduler can call scan_once()
    periodically.
    """

    def __init__(
        self,
        incoming_dir: str | Path,
        jobs: IngestionJobService,
    ):
        self.file_source = (
            FileSource(
                incoming_dir
            )
        )

        self.jobs = jobs

        self.worker = (
            IngestionWorker(
                jobs
            )
        )

        self.processed_files: set[
            str
        ] = set()

    def scan_once(self):
        results = []

        files = (
            self.file_source
            .collect()
        )

        for path in files:

            key = str(
                path.resolve()
            )

            if key in (
                self.processed_files
            ):
                continue

            job = self.jobs.create(
                IngestionJobCreate(
                    source_type="file",
                    mode=(
                        IngestionMode
                        .AUTOMATIC
                    ),
                    filename=path.name,
                    path=str(path),
                )
            )

            result = (
                self.worker
                .process(
                    job
                )
            )

            results.append(
                result
            )

            if (
                result.status.value
                != "failed"
            ):
                self.processed_files.add(
                    key
                )

        return results
