from datetime import date

from pydantic import BaseModel, Field


class HydrologyObservation(BaseModel):
    observation_date: date
    region: str

    station_name_raw: str
    station_name: str

    critical_level_cm: float | None = None
    water_level_cm: float | None = None
    water_level_change_cm: float | None = None
    discharge_m3_s: float | None = None

    water_state_raw: str | None = None

    level_only_post: bool = False
    standing_water: bool = False

    source_language: str | None = None

    source_asset_id: str
    source_url: str | None = None
    source_page_url: str | None = None

    source_page: int | None = None
    source_table_id: str | None = None
    source_row: int | None = None

    extraction_method: str = "pdf_table"

    quality_flags: list[str] = Field(
        default_factory=list
    )


class ReservoirObservation(BaseModel):
    observation_date: date
    region: str

    reservoir_name_raw: str
    reservoir_name: str

    normal_level_m: float | None = None
    normal_volume_mln_m3: float | None = None

    actual_level_m: float | None = None
    actual_volume_mln_m3: float | None = None

    inflow_m3_s: float | None = None
    release_m3_s: float | None = None

    source_language: str | None = None

    source_asset_id: str
    source_url: str | None = None
    source_page_url: str | None = None

    source_page: int | None = None
    source_table_id: str | None = None
    source_row: int | None = None

    extraction_method: str = "pdf_table"

    quality_flags: list[str] = Field(
        default_factory=list
    )


class KazhydrometExtractionResult(BaseModel):
    asset_id: str
    publication_date: date
    region: str

    hydrology: list[
        HydrologyObservation
    ] = Field(default_factory=list)

    reservoirs: list[
        ReservoirObservation
    ] = Field(default_factory=list)

    warnings: list[str] = Field(
        default_factory=list
    )
