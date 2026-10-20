from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal


Metadata = tuple[tuple[str, Any], ...]
RunState = Literal["discovered", "partial", "complete", "failed", "retired"]


@dataclass(frozen=True, slots=True)
class ForecastVariable:
    variable_id: str
    label: str
    kind: Literal["scalar", "vector", "categorical", "derived"]
    units: str
    levels: tuple[str, ...]
    description: str = ""
    accumulation: bool = False
    explicit_lightning: bool = False


@dataclass(frozen=True, slots=True)
class LeadRule:
    start: int
    end: int
    step: int

    def values(self) -> tuple[int, ...]:
        return tuple(range(self.start, self.end + 1, self.step))


@dataclass(frozen=True, slots=True)
class ForecastModel:
    model_id: str
    label: str
    provider: str
    source_url: str
    cycles_utc: tuple[int, ...]
    spatial_resolution_degrees: float
    lead_rules: tuple[tuple[int, tuple[LeadRule, ...]], ...]
    variables: tuple[ForecastVariable, ...]
    licence: str = "Refer to the official provider distribution terms"

    def rules_for_cycle(self, cycle_hour: int) -> tuple[LeadRule, ...]:
        for cycle, rules in self.lead_rules:
            if cycle == cycle_hour:
                return rules
        raise ValueError(f"cycle {cycle_hour} is not registered for {self.model_id}")


@dataclass(frozen=True, slots=True)
class ForecastRunManifest:
    run_id: str
    model_id: str
    run_time: datetime
    discovered_at: datetime
    status: RunState
    lead_hours: tuple[int, ...]
    variable_ids: tuple[str, ...]
    available_from: datetime | None = None
    available_to: datetime | None = None
    gaps: tuple[int, ...] = ()
    source_url: str = ""
    metadata: Metadata = ()


@dataclass(frozen=True, slots=True)
class ForecastAsset:
    asset_id: str
    run_id: str
    model_id: str
    variable_id: str
    level: str
    lead_hour: int
    valid_time: datetime
    source_url: str
    source_units: str
    checksum: str | None = None
    etag: str | None = None
    byte_size: int | None = None
    metadata: Metadata = ()


@dataclass(frozen=True, slots=True)
class ForecastArtifact:
    artifact_id: str
    asset_id: str
    run_id: str
    model_id: str
    variable_id: str
    valid_time: datetime
    uri: str
    sha256: str
    format: Literal["cog", "json", "png", "netcdf", "grib"]
    processing_profile: str
    units: str
    level: str = "surface"
    extent: tuple[float, float, float, float] | None = None
    statistics: Metadata = ()
    metadata: Metadata = ()
    source_url: str = ""
    source_units: str = ""

    @property
    def path(self) -> Path:
        return Path(self.uri)
