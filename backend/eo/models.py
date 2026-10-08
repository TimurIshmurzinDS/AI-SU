from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


@dataclass(frozen=True)
class EOAsset:
    key: str
    href: str
    media_type: str | None = None
    bands: tuple[str, ...] = ()


@dataclass(frozen=True)
class EOScene:
    provider: str
    collection: str
    scene_id: str
    acquisition_datetime: str
    bbox: tuple[float, float, float, float]
    geometry: dict[str, Any]
    cloud_cover: float | None
    assets: dict[str, EOAsset]
    source_url: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ActionType(str, Enum):
    FOCUS_ENTITY = "FOCUS_ENTITY"
    SHOW_REFERENCE_LAYER = "SHOW_REFERENCE_LAYER"
    SHOW_EO_SCENE = "SHOW_EO_SCENE"
    SHOW_WATER_MASK = "SHOW_WATER_MASK"
    COMPARE_WATER_EXTENT = "COMPARE_WATER_EXTENT"
    SHOW_DERIVED_VECTOR = "SHOW_DERIVED_VECTOR"


class ActionStatus(str, Enum):
    READY = "READY"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True)
class GeospatialAction:
    action_id: str
    action_type: ActionType
    target_entity_id: str
    geometry_id: str | None
    temporal_parameters: dict[str, str]
    inputs: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    output_layer_type: str | None = None
    style_hint: str | None = None
    status: ActionStatus = ActionStatus.READY
    reason: str | None = None


@dataclass(frozen=True)
class GeospatialActionPlan:
    plan_id: str
    actions: tuple[GeospatialAction, ...]
    state: str
    reason: str | None = None


@dataclass(frozen=True)
class RasterWindow:
    green: Any
    nir: Any
    transform: tuple[float, float, float, float, float, float]
    crs: str
    green_nodata: float | None = None
    nir_nodata: float | None = None
    scl: Any = None
    backend: str = "TEST_FALLBACK"


@dataclass(frozen=True)
class WaterExtentResult:
    area_m2: float | None
    area_km2: float | None
    valid_pixels: int
    excluded_pixels: int
    aoi_pixels: int
    threshold: float
    area_crs: str
    ndwi: Any
    water_mask: Any
    valid_mask: Any
    water_geometry: dict[str, Any]
    coverage_fraction: float
    valid_pixel_ratio: float = 0.0
    excluded_pixel_ratio: float = 0.0
    cloud_or_shadow_ratio: float | None = None
    spatial_resolution_m: float | None = None
    reference_validation_status: str = "NOT_VALIDATED"
    validation_metrics: dict[str, float | int | None] | None = None
    processing_backend: str = "TEST_FALLBACK"
    ndwi_mean: float | None = None
    water_fraction_valid: float | None = None
    scene_coverage_fraction: float = 0.0
    quality_status: str = "UNKNOWN"
    blocker_code: str | None = None


@dataclass(frozen=True)
class WaterComparison:
    area_a_m2: float
    area_b_m2: float
    delta_area_m2: float
    relative_change: float | None
    equivalent_method: bool


@dataclass(frozen=True)
class GeometryValidationRecord:
    geometry_id: str
    canonical_entity_id: str
    validity: str
    area_km2: float
    crs: str
    source: str
    source_asset_id: str | None
    validation_notes: tuple[str, ...]
    checksum_sha256: str
    retrieved_at: str
    published_at: str | None
    identity_basis: str
    reviewer: str | None
    geometry_type: str = "Polygon"
    provenance: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TemporalAlignmentRecord:
    eo_datetime: str
    observation_datetime: str
    delta_hours: float | None
    delta_days: float
    matching_policy: str
    acceptable_window_hours: float
    match_status: str
    acceptable_window_days: float | None = None


@dataclass(frozen=True)
class ScientificAnalysisResult:
    analysis_id: str
    analysis_type: str
    entity_ids: tuple[str, ...]
    input_evidence_ids: tuple[str, ...]
    computation_ids: tuple[str, ...]
    time_range: tuple[str | None, str | None]
    sample_size: int
    metrics: dict[str, Any]
    evidence_state: str
    limitations: tuple[str, ...]
    provenance: dict[str, Any]
