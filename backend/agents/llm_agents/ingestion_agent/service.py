from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.ingestion.orchestrator import (
    IngestionOrchestrator,
)

from .agent import (
    IngestionAgent,
)

from .schemas import (
    GraphChangeProposal,
)


class KnowledgeIngestionService:
    """
    One public entry point for Agent #1.

    The caller does not need to know whether
    incoming information is:
    - sensor data;
    - anomaly output;
    - forecast;
    - CSV;
    - XLSX;
    - JSON.
    """

    def __init__(self):
        self.orchestrator = (
            IngestionOrchestrator()
        )

        self.agent = (
            IngestionAgent()
        )

    def ingest_payload(
        self,
        payload: Any,
    ) -> GraphChangeProposal:

        candidate = (
            self.orchestrator
            .ingest_payload(
                payload
            )
        )

        return (
            self.agent.process(
                candidate
            )
        )

    def ingest_file(
        self,
        path: str | Path,
    ) -> GraphChangeProposal:

        candidate = (
            self.orchestrator
            .ingest_file(
                path
            )
        )

        return (
            self.agent.process(
                candidate
            )
        )
