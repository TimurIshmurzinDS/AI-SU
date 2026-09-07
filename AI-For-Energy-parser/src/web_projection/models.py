from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProjectionAction:
    kind: str
    key: str
    action: str
    payload: dict[str, Any] = field(
        default_factory=dict
    )


@dataclass
class ProjectionSummary:
    sources_inserted: int = 0
    sources_reused: int = 0

    documents_inserted: int = 0
    documents_reused: int = 0

    entities_inserted: int = 0
    entities_reused: int = 0

    parameters_inserted: int = 0
    parameters_reused: int = 0

    observations_inserted: int = 0
    observations_reused: int = 0

    provenance_inserted: int = 0
    provenance_reused: int = 0

    metadata_skipped: int = 0

    graph_entities: int = 0
    graph_relations: int = 0
    graph_loaded: bool = False
