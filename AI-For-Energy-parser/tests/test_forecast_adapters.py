from __future__ import annotations

import hashlib
import bz2
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from src.forecast.adapters.base import TransportResponse
from src.forecast.adapters.ecmwf import EcmwfOpenDataAdapter
from src.forecast.adapters.gfs import GfsAdapter
from src.forecast.adapters.icon import IconAdapter
from src.forecast.models import ForecastAsset


FIXTURES = Path(__file__).parent / "fixtures" / "forecast"
NOW = datetime(2026, 10, 20, 8, tzinfo=UTC)
KZ_BBOX = (46.0, 40.0, 88.0, 56.0)


class FixtureTransport:
    def __init__(self, body: bytes, *, failures: int = 0) -> None:
        self.body = body
        self.failures = failures
        self.calls: list[tuple[str, str, dict[str, str]]] = []

    def __call__(self, method: str, url: str, headers: dict[str, str]) -> TransportResponse:
        self.calls.append((method, url, headers))
        if self.failures:
            self.failures -= 1
            return TransportResponse(503, b"temporary", {})
        return TransportResponse(200, self.body, {"etag": '"fixture-v1"'})


@pytest.mark.parametrize(
    ("adapter_factory", "fixture", "model_id", "expected_leads"),
    [
        (GfsAdapter, "gfs_index.html", "gfs", (0, 1, 3)),
        (lambda **kw: EcmwfOpenDataAdapter(model_id="ifs", **kw), "ecmwf_index.json", "ifs", (0, 3, 6)),
        (lambda **kw: EcmwfOpenDataAdapter(model_id="aifs", **kw), "ecmwf_index.json", "aifs", (0, 6, 12)),
        (IconAdapter, "icon_index.html", "icon", (0, 1, 3)),
    ],
)
def test_discovery_uses_saved_official_indexes_without_acquiring_grids(
    adapter_factory, fixture: str, model_id: str, expected_leads: tuple[int, ...]
) -> None:
    transport = FixtureTransport((FIXTURES / fixture).read_bytes())
    adapter = adapter_factory(transport=transport)

    runs = adapter.discover_runs(NOW)

    run = next(item for item in runs if item.model_id == model_id and item.run_time.hour == 0)
    assert run.lead_hours == expected_leads
    assert run.status == "partial"
    assert all(call[0] == "GET" for call in transport.calls)
    assert len(transport.calls) == 1
    assert not any(".grib" in call[1] for call in transport.calls)


def test_asset_discovery_is_bounded_by_variables_and_kazakhstan_bbox() -> None:
    transport = FixtureTransport((FIXTURES / "gfs_index.html").read_bytes())
    adapter = GfsAdapter(transport=transport)
    run = adapter.discover_runs(NOW)[0]

    assets = adapter.discover_assets(run, ("air_temperature_2m",), KZ_BBOX)

    assert len(assets) == len(run.lead_hours)
    assert {asset.variable_id for asset in assets} == {"air_temperature_2m"}
    assert all("filter_gfs_0p25.pl" in asset.source_url for asset in assets)
    assert all("leftlon=46.0" in asset.source_url for asset in assets)
    assert len(transport.calls) == 1

    with pytest.raises(ValueError, match="not available"):
        adapter.discover_assets(run, ("made_up",), KZ_BBOX)
    with pytest.raises(ValueError, match="bounding box"):
        adapter.discover_assets(run, ("air_temperature_2m",), (-200, 40, 88, 56))


def test_gfs_does_not_request_undefined_analysis_accumulation() -> None:
    transport = FixtureTransport((FIXTURES / "gfs_index.html").read_bytes())
    adapter = GfsAdapter(transport=transport)
    run = adapter.discover_runs(NOW)[0]

    assets = adapter.discover_assets(
        run, ("wind_10m", "precipitation_accumulation"), KZ_BBOX
    )

    assert any(asset.lead_hour == 0 and asset.variable_id == "wind_10m" for asset in assets)
    assert not any(
        asset.lead_hour == 0 and asset.variable_id == "precipitation_accumulation"
        for asset in assets
    )


def test_ecmwf_absolute_directory_href_is_not_duplicated() -> None:
    href = (
        "/forecasts/20261020/06z/aifs-single/0p25/oper/"
        "20261020060000-0h-oper-fc.grib2"
    )

    def transport(_method, url, _headers):
        if url == EcmwfOpenDataAdapter.index_url:
            return TransportResponse(200, b"", {})
        return TransportResponse(200, f'<a href="{href}">grid</a>'.encode(), {})

    adapter = EcmwfOpenDataAdapter(model_id="aifs", transport=transport)
    run = adapter.discover_runs(NOW)[0]
    asset = adapter.discover_assets(run, ("air_temperature_2m",), KZ_BBOX)[0]

    assert asset.source_url == f"https://data.ecmwf.int{href}"
    assert asset.source_url.count("/forecasts/") == 1


def test_aifs_assets_publish_explicit_grib_field_selectors() -> None:
    adapter = EcmwfOpenDataAdapter(
        model_id="aifs",
        transport=FixtureTransport((FIXTURES / "ecmwf_index.json").read_bytes()),
    )
    run = next(item for item in adapter.discover_runs(NOW) if item.model_id == "aifs")

    assets = adapter.discover_assets(
        run,
        ("wind_10m", "air_temperature_2m", "mean_sea_level_pressure"),
        KZ_BBOX,
    )
    selectors = {asset.variable_id: dict(asset.metadata)["grib_short_names"] for asset in assets if asset.lead_hour == 0}

    assert selectors == {
        "wind_10m": ("10u", "10v"),
        "air_temperature_2m": ("2t",),
        "mean_sea_level_pressure": ("msl",),
    }
    assert len({asset.source_url for asset in assets if asset.lead_hour == 0}) == 1


def test_icon_assets_use_variable_specific_files_and_combine_wind_components() -> None:
    adapter = IconAdapter(
        transport=FixtureTransport((FIXTURES / "icon_index.html").read_bytes())
    )
    run = adapter.discover_runs(NOW)[0]

    assets = adapter.discover_assets(
        run,
        ("wind_10m", "precipitation_accumulation", "air_temperature_2m"),
        KZ_BBOX,
    )
    at_zero = {asset.variable_id: asset for asset in assets if asset.lead_hour == 0}

    assert "/u_10m/" in at_zero["wind_10m"].source_url
    assert tuple(dict(at_zero["wind_10m"].metadata)["provider_urls"])[1].find("/v_10m/") > 0
    assert "/tot_prec/" in at_zero["precipitation_accumulation"].source_url
    assert "/t_2m/" in at_zero["air_temperature_2m"].source_url
    assert len({asset.source_url for asset in at_zero.values()}) == 3


def test_icon_acquire_decompresses_provider_bzip2_payload(tmp_path) -> None:
    payload = b"GRIB-fixture"
    adapter = IconAdapter(transport=FixtureTransport(bz2.compress(payload)))
    asset = ForecastAsset(
        asset_id="icon-temperature",
        run_id="icon-20261020T00Z",
        model_id="icon",
        variable_id="air_temperature_2m",
        level="2_m_above_ground",
        lead_hour=0,
        valid_time=NOW,
        source_url=(
            "https://opendata.dwd.de/weather/nwp/icon/grib/00/t_2m/"
            "icon_global_icosahedral_single-level_2026102000_000_2d_t_2m.grib2.bz2"
        ),
        source_units="K",
        metadata=(("provider_urls", (
            "https://opendata.dwd.de/weather/nwp/icon/grib/00/t_2m/"
            "icon_global_icosahedral_single-level_2026102000_000_2d_t_2m.grib2.bz2",
        )),),
    )

    target = adapter.acquire(asset, tmp_path / "temperature.grib2")

    assert target.read_bytes() == payload
    assert target.with_name(target.name + ".sha256").is_file()


def test_missing_provider_lead_is_a_gap_not_a_fabricated_asset() -> None:
    adapter = GfsAdapter(
        transport=FixtureTransport((FIXTURES / "gfs_index.html").read_bytes())
    )
    run = adapter.discover_runs(NOW)[0]

    assert 2 in run.gaps
    assert 2 not in run.lead_hours


def test_transport_retries_and_uses_conditional_request() -> None:
    transport = FixtureTransport(
        (FIXTURES / "gfs_index.html").read_bytes(), failures=1
    )
    adapter = GfsAdapter(transport=transport, retries=2)

    adapter.discover_runs(NOW)
    adapter.discover_runs(NOW)

    assert len(transport.calls) == 3
    assert transport.calls[-1][2]["If-None-Match"] == '"fixture-v1"'


def test_transport_retries_a_transient_read_timeout() -> None:
    attempts = 0

    def transport(_method, _url, _headers):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("provider stalled")
        return TransportResponse(
            200,
            (FIXTURES / "gfs_index.html").read_bytes(),
            {},
        )

    adapter = GfsAdapter(transport=transport, retries=2)

    assert adapter.discover_runs(NOW)
    assert attempts == 2


def test_acquire_rejects_non_allowlisted_url_and_verifies_checksum(tmp_path) -> None:
    payload = b"bounded forecast bytes"
    transport = FixtureTransport(payload)
    adapter = GfsAdapter(transport=transport)
    digest = hashlib.sha256(payload).hexdigest()
    valid = ForecastAsset(
        asset_id="asset-1",
        run_id="gfs-20261020T00Z",
        model_id="gfs",
        variable_id="air_temperature_2m",
        level="2_m_above_ground",
        lead_hour=0,
        valid_time=NOW,
        source_url="https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl?file=test",
        source_units="K",
        checksum=digest,
    )

    destination = adapter.acquire(valid, tmp_path / "asset.grib2")

    assert destination.read_bytes() == payload
    assert not destination.with_suffix(".grib2.part").exists()

    evil = ForecastAsset(
        **{field: getattr(valid, field) for field in valid.__dataclass_fields__}
    )
    object.__setattr__(evil, "source_url", "https://evil.example/forecast")
    with pytest.raises(ValueError, match="allowlisted"):
        adapter.acquire(evil, tmp_path / "evil.grib2")

    empty_adapter = GfsAdapter(transport=FixtureTransport(b""))
    with pytest.raises(RuntimeError, match="empty payload"):
        empty_adapter.acquire(valid, tmp_path / "empty.grib2")
    assert not (tmp_path / "empty.grib2").exists()
