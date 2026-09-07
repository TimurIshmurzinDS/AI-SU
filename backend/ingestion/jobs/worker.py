from __future__ import annotations

from backend.agents.llm_agents.ingestion_agent.service import (
    KnowledgeIngestionService,
)

from .schemas import (
    IngestionJob,
    IngestionJobStatus,
)

from .service import (
    IngestionJobService,
)


class IngestionWorker:
    def __init__(
        self,
        jobs: IngestionJobService,
    ):
        self.jobs = jobs

        self.ingestion = (
            KnowledgeIngestionService()
        )

    def process(
        self,
        job: IngestionJob,
        payload=None,
    ) -> IngestionJob:

        self.jobs.update_status(
            job.id,
            IngestionJobStatus.PROCESSING,
        )

        try:
            if payload is not None:
                proposal = (
                    self.ingestion
                    .ingest_payload(
                        payload
                    )
                )

            elif job.path:
                proposal = (
                    self.ingestion
                    .ingest_file(
                        job.path
                    )
                )

            else:
                raise ValueError(
                    "Job has neither "
                    "payload nor file path"
                )

            return self.jobs.complete(
                job.id,
                proposal.model_dump(
                    mode="json"
                ),
            )

        except Exception as exc:
            return self.jobs.fail(
                job.id,
                str(exc),
            )
