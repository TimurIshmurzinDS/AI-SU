from __future__ import annotations

import json
from contextlib import nullcontext

import pytest

rasterio = pytest.importorskip("rasterio")
RasterioIOError = pytest.importorskip("rasterio.errors").RasterioIOError

from backend.eo.config import EOConfig
from backend.eo.diagnostics import sanitize_remote_error
from backend.eo import smoke


def _config():
    return EOConfig(True, "copernicus_stac",
                    "https://stac.dataspace.copernicus.eu/v1",
                    "eodata.dataspace.copernicus.eu",
                    "access-local-test", "secret-local-test")


@pytest.mark.parametrize(("error", "stage", "code"), [
    (RasterioIOError("remote JP2 open failed"), "RASTERIO_OPEN_B03", "RASTERIO_REMOTE_OPEN_ERROR"),
    (RasterioIOError("AccessDenied"), "RASTERIO_OPEN_B03", "S3_ACCESS_DENIED"),
    (RasterioIOError("InvalidAccessKeyId"), "RASTERIO_OPEN_B03", "S3_AUTHENTICATION_ERROR"),
    (RasterioIOError("JP2OpenJPEG driver not available"), "RASTERIO_OPEN_B03", "GDAL_JP2_DRIVER_MISSING"),
    (RasterioIOError("NoSuchKey"), "RASTERIO_OPEN_B03", "S3_OBJECT_NOT_FOUND"),
    (RasterioIOError("endpoint connection refused"), "RASTERIO_OPEN_B03", "S3_ENDPOINT_ERROR"),
    (RasterioIOError("read failed"), "WINDOW_READ_B08", "RASTER_WINDOW_READ_ERROR"),
    (ValueError("UNTRUSTED_ASSET_URL"), "ASSET_RESOLUTION", "ASSET_PATH_INVALID"),
    (RuntimeError("CDSE_S3_CREDENTIALS_MISSING"), "S3_AUTH_SETUP", "S3_CREDENTIALS_MISSING"),
    (RuntimeError("search failed"), "STAC_SEARCH", "STAC_ERROR"),
])
def test_remote_errors_have_specific_safe_codes(error, stage, code):
    result = sanitize_remote_error(error, stage)
    assert result["success"] is False
    assert result["stage"] == stage
    assert result["error_type"] == type(error).__name__
    assert result["error_code"] == code


def test_secret_bearing_exception_is_never_echoed():
    raw = ("Authorization: Bearer bearer-test CDSE_S3_ACCESS_KEY=access-local-test "
           "CDSE_S3_SECRET_KEY=secret-local-test AWS_ACCESS_KEY_ID=access-local-test "
           "AWS_SECRET_ACCESS_KEY=secret-local-test "
           "https://eodata.dataspace.copernicus.eu/object?X-Amz-Signature=signed-test")
    payload = json.dumps(sanitize_remote_error(RasterioIOError(raw), "RASTERIO_OPEN_B03"))
    for secret in ("access-local-test", "secret-local-test", "bearer-test",
                   "signed-test", "Authorization", "X-Amz-Signature"):
        assert secret not in payload


def test_smoke_returns_exact_failing_stage_without_network(monkeypatch):
    monkeypatch.setattr(smoke, "cdse_raster_env", lambda _options: nullcontext())
    class Scene:
        scene_id = "scene-fixture"
        acquisition_datetime = "2025-05-09T10:00:00Z"
        cloud_cover = 12.0
        assets = {}

    class Asset:
        href = "s3://eodata/Sentinel-2/MSI/L2A/2025/B03.jp2"

    class Adapter:
        def search_scenes(self, *_args, **_kwargs):
            return [Scene()]

        def resolve_assets(self, _scene):
            return {"B03_10m": Asset(), "B08_10m": Asset()}

    monkeypatch.setattr(smoke, "save_probe", lambda **_kwargs: None)

    def fail_on_read(_href, _options, *, band, set_stage):
        set_stage(f"RASTERIO_OPEN_{band}")
        set_stage(f"WINDOW_READ_{band}")
        raise RasterioIOError("AccessDenied secret-local-test")

    monkeypatch.setattr(smoke, "_small_window", fail_on_read)
    result = smoke.run_live_smoke(config=_config(), adapter=Adapter())
    assert result["success"] is False
    assert result["stage"] == "WINDOW_READ_B03"
    assert result["error_code"] == "S3_ACCESS_DENIED"
    assert "secret-local-test" not in json.dumps(result)


def test_disabled_config_stops_before_stac_without_network(monkeypatch):
    monkeypatch.setattr(smoke, "save_probe", lambda **_kwargs: None)
    disabled = EOConfig(False, "copernicus_stac",
                        "https://stac.dataspace.copernicus.eu/v1",
                        "eodata.dataspace.copernicus.eu", None, None)
    result = smoke.run_live_smoke(config=disabled)
    assert result["stage"] == "CONFIG_CHECK"
    assert result["error_code"] == "EO_PROVIDER_DISABLED"


def test_smoke_reports_second_band_stage_without_network(monkeypatch):
    monkeypatch.setattr(smoke, "cdse_raster_env", lambda _options: nullcontext())
    class Scene:
        scene_id = "scene-fixture"
        acquisition_datetime = "2025-05-09T10:00:00Z"
        cloud_cover = 12.0
        assets = {}

    class Asset:
        href = "s3://eodata/Sentinel-2/MSI/L2A/2025/B03.jp2"

    class Adapter:
        def search_scenes(self, *_args, **_kwargs):
            return [Scene()]

        def resolve_assets(self, _scene):
            return {"B03_10m": Asset(), "B08_10m": Asset()}

    monkeypatch.setattr(smoke, "save_probe", lambda **_kwargs: None)

    def fail_on_second_band(_href, _options, *, band, set_stage):
        set_stage(f"RASTERIO_OPEN_{band}")
        if band == "B08":
            raise RasterioIOError("NoSuchKey")
        set_stage(f"WINDOW_READ_{band}")
        return {"driver": "JP2OpenJPEG", "window_dimensions": [32, 32]}

    monkeypatch.setattr(smoke, "_small_window", fail_on_second_band)
    result = smoke.run_live_smoke(config=_config(), adapter=Adapter())
    assert result["stage"] == "RASTERIO_OPEN_B08"
    assert result["error_code"] == "S3_OBJECT_NOT_FOUND"


@pytest.mark.parametrize("fail_at, expected_stage", [
    ("open", "RASTERIO_OPEN_B03"),
    ("read", "WINDOW_READ_B03"),
])
def test_small_window_marks_actual_rasterio_failure_stage(monkeypatch, fail_at, expected_stage):
    stages = []
    monkeypatch.setattr(smoke, "cdse_raster_env", lambda _options: nullcontext())

    class FakeSource:
        width = 32
        height = 32

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, *_args, **_kwargs):
            raise RasterioIOError("fixture read failure")

    def fake_open(_href):
        if fail_at == "open":
            raise RasterioIOError("fixture open failure")
        return FakeSource()

    monkeypatch.setattr(rasterio, "Env", lambda **_kwargs: nullcontext())
    monkeypatch.setattr(rasterio, "open", fake_open)
    with pytest.raises(RasterioIOError):
        smoke._small_window("s3://eodata/fixture.jp2", {}, band="B03", set_stage=stages.append)
    assert stages[-1] == expected_stage


def test_missing_boto3_is_reported_at_auth_setup_without_secrets(monkeypatch):
    class Scene:
        scene_id = "scene-fixture"
        acquisition_datetime = "2025-05-09T10:00:00Z"
        cloud_cover = 12.0
        assets = {}

    class Asset:
        href = "s3://eodata/Sentinel-2/MSI/L2A/2025/B03.jp2"

    class Adapter:
        def search_scenes(self, *_args, **_kwargs):
            return [Scene()]

        def resolve_assets(self, _scene):
            return {"B03_10m": Asset(), "B08_10m": Asset()}

    monkeypatch.setattr(smoke, "save_probe", lambda **_kwargs: None)
    monkeypatch.setattr(smoke, "cdse_raster_env", lambda _options: (_ for _ in ()).throw(RuntimeError("CDSE_BOTO3_MISSING")))
    result = smoke.run_live_smoke(config=_config(), adapter=Adapter())
    assert result["stage"] == "S3_AUTH_SETUP"
    assert result["error_code"] == "S3_CLIENT_DEPENDENCY_MISSING"
    assert "secret-local-test" not in json.dumps(result)
