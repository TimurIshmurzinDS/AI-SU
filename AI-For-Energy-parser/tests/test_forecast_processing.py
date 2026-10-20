from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pytest
import rasterio
import xarray as xr

from src.forecast.models import ForecastAsset
from src.forecast.processing import (
    KAZAKHSTAN_BBOX,
    derive_accumulation_interval,
    open_normalized_grid,
)
from src.forecast import processing
from src.forecast.products import (
    build_cyclone_candidates,
    build_scalar_product,
    build_wind_product,
)


VALID_TIME = datetime(2026, 10, 20, 6, tzinfo=UTC)


def _asset(variable_id: str = "air_temperature_2m") -> ForecastAsset:
    return ForecastAsset(
        asset_id=f"asset-{variable_id}",
        run_id="gfs-20261020T00Z",
        model_id="gfs",
        variable_id=variable_id,
        level="2_m_above_ground",
        lead_hour=6,
        valid_time=VALID_TIME,
        source_url="https://nomads.ncep.noaa.gov/fixture",
        source_units="K",
        checksum="a" * 64,
    )


def _dataset() -> xr.Dataset:
    lat = np.array([39.0, 42.0, 50.0, 58.0])
    lon = np.array([46.0, 60.0, 90.0, 350.0])
    values = np.arange(16, dtype="float32").reshape(4, 4) + 273.15
    values[1, 1] = np.nan
    return xr.Dataset(
        {"air_temperature_2m": (("latitude", "longitude"), values, {"units": "K"})},
        coords={"latitude": lat, "longitude": lon},
    )


def test_open_grid_normalizes_longitude_clips_kazakhstan_and_preserves_values(tmp_path) -> None:
    path = tmp_path / "sample_grid.nc"
    source = _dataset()
    source.to_netcdf(path, engine="h5netcdf")

    normalized = open_normalized_grid(path, _asset())

    assert tuple(normalized.lon.values) == (46.0, 60.0)
    assert tuple(normalized.lat.values) == (42.0, 50.0)
    assert float(normalized.air_temperature_2m.sel(lat=50, lon=46)) == pytest.approx(
        float(source.air_temperature_2m.sel(latitude=50, longitude=46))
    )
    assert normalized.attrs["source_url"].startswith("https://nomads")
    assert normalized.attrs["clip_bbox"] == list(KAZAKHSTAN_BBOX)


def test_grib_asset_selectors_open_and_merge_only_requested_fields(tmp_path, monkeypatch) -> None:
    path = tmp_path / "aifs.grib2"
    path.write_bytes(b"fixture")
    calls = []

    def fake_open_dataset(_path, *, engine=None, backend_kwargs=None):
        calls.append((engine, backend_kwargs))
        short_name = backend_kwargs["filter_by_keys"]["shortName"]
        variable = "u10" if short_name == "10u" else "v10"
        return xr.Dataset(
            {variable: (("latitude", "longitude"), np.ones((2, 2)))},
            coords={"latitude": [44.0, 50.0], "longitude": [60.0, 70.0]},
        )

    monkeypatch.setattr(processing.xr, "open_dataset", fake_open_dataset)
    asset = ForecastAsset(
        **{
            field: getattr(_asset("wind_10m"), field)
            for field in _asset("wind_10m").__dataclass_fields__
        }
    )
    object.__setattr__(asset, "model_id", "aifs")
    object.__setattr__(asset, "metadata", (("grib_short_names", ("10u", "10v")),))

    normalized = open_normalized_grid(path, asset)

    assert [call[1]["filter_by_keys"]["shortName"] for call in calls] == ["10u", "10v"]
    assert set(normalized.data_vars) == {"u10", "v10"}


def test_scalar_product_converts_units_preserves_nodata_and_is_deterministic(tmp_path) -> None:
    dataset = _dataset().rename({"latitude": "lat", "longitude": "lon"}).sel(
        lat=slice(40, 56), lon=slice(46, 88)
    )
    dataset.attrs.update(
        model_id="gfs",
        run_id="gfs-20261020T00Z",
        asset_id="asset-temperature",
        source_url="https://nomads.ncep.noaa.gov/fixture",
        source_units="K",
    )

    first = build_scalar_product(dataset, "air_temperature_2m", VALID_TIME, tmp_path)
    second = build_scalar_product(dataset, "air_temperature_2m", VALID_TIME, tmp_path)

    assert first.sha256 == second.sha256
    assert first.units == "degC"
    with rasterio.open(first.uri) as raster:
        assert raster.driver == "GTiff"
        values = raster.read(1)
        assert values[0, 0] == pytest.approx(8.0, abs=0.01)
        assert np.isnan(values[1, 1])
        assert raster.tags()["processing_profile"] == "scalar-cog-v1"


def test_accumulation_interval_handles_provider_reset() -> None:
    dataset = xr.Dataset(
        {
            "precipitation_accumulation": (
                ("step", "lat", "lon"),
                np.array([[[0.0]], [[8.0]], [[2.0]]]),
                {"units": "kg m-2"},
            )
        },
        coords={"step": [0, 3, 6], "lat": [50.0], "lon": [70.0]},
    )

    interval = derive_accumulation_interval(dataset, "precipitation_accumulation", 6)

    assert float(interval.values[0, 0]) == 2.0
    assert interval.attrs["accumulation_semantics"] == "interval_with_reset_detection"


def test_wind_product_contains_real_uv_speed_direction_and_density_bound(tmp_path) -> None:
    dataset = xr.Dataset(
        {
            "u10": (("lat", "lon"), np.full((4, 4), 3.0)),
            "v10": (("lat", "lon"), np.full((4, 4), 4.0)),
        },
        coords={"lat": [42, 46, 50, 54], "lon": [48, 58, 68, 78]},
        attrs={"model_id": "gfs", "run_id": "gfs-20261020T00Z", "asset_id": "wind", "source_url": "https://nomads.ncep.noaa.gov/fixture", "source_units": "m s-1"},
    )

    artifact = build_wind_product(dataset, "u10", "v10", VALID_TIME, tmp_path)
    payload = json.loads(artifact.path.read_text(encoding="utf-8"))

    assert len(payload["vectors"]) <= 2500
    assert payload["vectors"][0]["speed"] == 5.0
    assert payload["vectors"][0]["direction_degrees"] == pytest.approx(216.87, abs=0.02)
    assert artifact.units == "m s-1"


def test_soil_depth_and_cyclone_diagnostic_metadata_are_explicit(tmp_path) -> None:
    soil = xr.Dataset(
        {"soil_temperature": (("lat", "lon"), np.full((2, 2), 280.0), {"units": "K", "soil_depth_cm": [0, 10]})},
        coords={"lat": [45, 50], "lon": [60, 70]},
        attrs={"model_id": "icon", "run_id": "icon-20261020T00Z", "asset_id": "soil", "source_url": "https://opendata.dwd.de/fixture", "source_units": "K"},
    )
    scalar = build_scalar_product(soil, "soil_temperature", VALID_TIME, tmp_path)
    assert dict(scalar.metadata)["soil_depth_cm"] == [0, 10]

    pressure = np.full((5, 5), 101500.0)
    pressure[2, 2] = 99000.0
    y, x = np.mgrid[-2:3, -2:3]
    cyclone = xr.Dataset(
        {
            "mean_sea_level_pressure": (("lat", "lon"), pressure),
            "u10": (("lat", "lon"), -y.astype(float)),
            "v10": (("lat", "lon"), x.astype(float)),
        },
        coords={"lat": np.arange(44, 49), "lon": np.arange(65, 70)},
        attrs={"model_id": "gfs", "run_id": "gfs-20261020T00Z", "asset_id": "cyclone", "source_url": "https://nomads.ncep.noaa.gov/fixture", "source_units": "Pa"},
    )
    diagnostic = build_cyclone_candidates(cyclone, VALID_TIME, tmp_path)
    payload = json.loads(diagnostic.path.read_text(encoding="utf-8"))

    assert payload["label"] == "Derived model diagnostic — not an observed cyclone"
    assert payload["algorithm_version"] == "cyclone-candidate-v1"
    assert payload["candidates"][0]["pressure_pa"] == 99000.0
