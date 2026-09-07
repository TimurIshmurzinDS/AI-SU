from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class GraphDBConfig:
    base_url: str = "http://localhost:7201"
    repository_id: str = "hydro-kg"
    timeout_seconds: int = 10

    semantic_graph_iri: str = (
        "https://aiforenergy.kz/graph/semantic"
    )

    provenance_graph_iri: str = (
        "https://aiforenergy.kz/graph/provenance"
    )

    @classmethod
    def from_env(cls):
        timeout_raw = os.getenv(
            "GRAPHDB_TIMEOUT",
            "10",
        )

        try:
            timeout = max(
                1,
                int(timeout_raw),
            )
        except ValueError:
            timeout = 10

        return cls(
            base_url=os.getenv(
                "GRAPHDB_BASE_URL",
                "http://localhost:7201",
            ).rstrip("/"),
            repository_id=os.getenv(
                "GRAPHDB_REPOSITORY",
                "hydro-kg",
            ),
            timeout_seconds=timeout,
            semantic_graph_iri=os.getenv(
                "GRAPHDB_SEMANTIC_GRAPH",
                "https://aiforenergy.kz/graph/semantic",
            ),
            provenance_graph_iri=os.getenv(
                "GRAPHDB_PROVENANCE_GRAPH",
                "https://aiforenergy.kz/graph/provenance",
            ),
        )

    @property
    def repository_url(self) -> str:
        return (
            f"{self.base_url}/repositories/"
            f"{self.repository_id}"
        )

    @property
    def statements_url(self) -> str:
        return (
            f"{self.repository_url}/statements"
        )
