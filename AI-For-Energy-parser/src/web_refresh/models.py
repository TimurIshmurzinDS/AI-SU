from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SnapshotRecord:
    source_name: str
    source_url: str
    sha256: str
    path: str
    retrieved_at: str
    bytes: int
    changed: bool


@dataclass
class FactVersion:
    identity_key: str
    canonical_fact_id: str
    global_entity_id: str
    subject_name: str
    parameter: str
    value: Any
    unit: str | None
    observed_date: str | None
    period_year: int | None
    comparator: str | None
    source_name: str
    source_url: str
    snapshot_sha256: str | None
    first_seen_at: str
    last_seen_at: str
    status: str
    version: int
    supersedes: str | None = None
    superseded_by: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
