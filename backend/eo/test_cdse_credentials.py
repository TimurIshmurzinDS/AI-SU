from __future__ import annotations

import json

import httpx
import pytest

from backend.eo.config import EOConfig, load_eo_config
from backend.eo.models import EOAsset, EOScene
from backend.eo.provider import CopernicusDataSpaceAdapter, _safe_asset_href
from backend.eo import provider_status
from backend.eo.smoke import TEST_AOI


def config(enabled=False, access=None, secret=None):
    return EOConfig(enabled, "copernicus_stac", "https://stac.dataspace.copernicus.eu/v1",
                    "eodata.dataspace.copernicus.eu", access, secret)


def scene(href="s3://eodata/Sentinel-2/MSI/L2A/2025/05/09/B03.jp2"):
    return EOScene("copernicus_dataspace", "sentinel-2-l2a",
                   "S2B_MSIL2A_20250509T053639_N0511_R005_T44TLN_20250509T074822",
                   "2025-05-09T10:00:00Z", (14, 50, 15, 51),
                   {"type": "Polygon", "coordinates": [[[14, 50], [15, 50],
                       [15, 51], [14, 51], [14, 50]]]}, 10,
                   {"B03_10m": EOAsset("B03_10m", href),
                    "B08_10m": EOAsset("B08_10m", href.replace("B03", "B08"))},
                   "https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/scene-test")


def test_disabled_and_configured_status_never_serializes_secrets():
    disabled = CopernicusDataSpaceAdapter(enabled=False, config=config())
    assert disabled.healthcheck()["state"] == "DISABLED"
    configured = CopernicusDataSpaceAdapter(enabled=True, config=config(True, "access-test", "secret-test"))
    payload = json.dumps(configured.healthcheck())
    assert configured.healthcheck()["credentials_configured"] is True
    assert "access-test" not in payload and "secret-test" not in payload
    assert "secret-test" not in repr(configured.config)


def test_new_flag_and_legacy_flag(monkeypatch):
    monkeypatch.delenv("EO_PROVIDER_ENABLED", raising=False)
    monkeypatch.setenv("EO_COPERNICUS_ENABLED", "true")
    assert load_eo_config().enabled
    monkeypatch.setenv("EO_PROVIDER_ENABLED", "false")
    assert not load_eo_config().enabled


def test_asset_href_rejects_foreign_host_and_query_credentials():
    assert _safe_asset_href("s3://eodata/Sentinel-2/MSI/L2A/2025/B03.jp2")
    assert not _safe_asset_href("s3://other/Sentinel-2/MSI/L2A/2025/B03.jp2")
    assert not _safe_asset_href("https://evil.example/B03.tif")
    assert not _safe_asset_href("https://eodata.dataspace.copernicus.eu/B03.tif?token=x")


def test_s3_credentials_pass_only_into_scoped_reader(monkeypatch):
    captured = {}
    def fake_reader(assets, aoi, *, env_options, stage_callback):
        captured["assets"] = assets
        captured["options"] = env_options
        captured["stage_callback"] = stage_callback
        return "window"
    monkeypatch.setattr("backend.eo.provider.read_aoi_window", fake_reader)
    adapter = CopernicusDataSpaceAdapter(enabled=True, config=config(True, "access-test", "secret-test"))
    assert adapter.fetch_aoi_window(scene(), scene().geometry) == "window"
    assert captured["options"]["AWS_S3_ENDPOINT"] == "eodata.dataspace.copernicus.eu"
    assert captured["options"]["AWS_ACCESS_KEY_ID"] == "access-test"
    assert captured["assets"]["B03_10m"]["scale"] == pytest.approx(0.0001)
    assert captured["assets"]["B03_10m"]["offset"] == pytest.approx(-0.1)


def test_provider_reports_safe_remote_error_code_without_secret(monkeypatch):
    def fake_reader(_assets, _aoi, *, env_options, stage_callback):
        stage_callback("RASTERIO_OPEN_B08")
        raise RuntimeError("AccessDenied secret-test")

    monkeypatch.setattr("backend.eo.provider.read_aoi_window", fake_reader)
    adapter = CopernicusDataSpaceAdapter(enabled=True, config=config(True, "access-test", "secret-test"))
    with pytest.raises(RuntimeError, match="^S3_ACCESS_DENIED$") as error:
        adapter.fetch_aoi_window(scene(), scene().geometry)
    assert "secret-test" not in str(error.value)


def test_provider_preserves_safe_aoi_domain_error(monkeypatch):
    def fake_reader(_assets, _aoi, *, env_options, stage_callback):
        stage_callback("WINDOW_READ_B03")
        raise ValueError("AOI_OUTSIDE_SCENE")

    monkeypatch.setattr("backend.eo.provider.read_aoi_window", fake_reader)
    adapter = CopernicusDataSpaceAdapter(enabled=True, config=config(True, "access-test", "secret-test"))
    with pytest.raises(RuntimeError, match="^AOI_OUTSIDE_SCENE$"):
        adapter.fetch_aoi_window(scene(), scene().geometry)


def test_missing_credentials_and_foreign_asset_controlled_errors():
    adapter = CopernicusDataSpaceAdapter(enabled=True, config=config(True))
    with pytest.raises(RuntimeError, match="CDSE_S3_CREDENTIALS_MISSING"):
        adapter.fetch_aoi_window(scene(), scene().geometry)
    with pytest.raises(ValueError, match="UNTRUSTED_ASSET_URL"):
        adapter.resolve_assets(scene("https://evil.example/B03.tif"))


def test_status_probe_has_no_secrets_and_cannot_override_missing_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(provider_status, "STATUS_PATH", tmp_path / "status.json")
    provider_status.save_probe(stac_reachable=True, asset_access_ready=True)
    status = provider_status.status_with_probe(
        CopernicusDataSpaceAdapter(enabled=True, config=config(True)).healthcheck()
    )
    assert status["state"] == "STAC_REACHABLE"
    assert status["asset_access_ready"] is False
    assert set(json.loads((tmp_path / "status.json").read_text())) == {
        "checked_at", "stac_reachable", "asset_access_ready", "error",
        "stage", "error_code",
    }


def test_partial_stac_success_keeps_raster_failure_visible_without_provider_wide_error(tmp_path, monkeypatch):
    monkeypatch.setattr(provider_status, "STATUS_PATH", tmp_path / "status.json")
    provider_status.save_probe(stac_reachable=True, asset_access_ready=False, error=True,
                               stage="RASTERIO_OPEN_B03", error_code="S3_ACCESS_DENIED")
    status = provider_status.status_with_probe(
        CopernicusDataSpaceAdapter(enabled=True, config=config(True, "access-test", "secret-test")).healthcheck()
    )
    assert status["state"] == "STAC_REACHABLE"
    assert status["asset_access_issue"] is True
    assert status["asset_access_ready"] is False
    assert status["last_probe"]["stage"] == "RASTERIO_OPEN_B03"
    assert status["last_probe"]["error_code"] == "S3_ACCESS_DENIED"
    assert "secret-test" not in json.dumps(status)


def test_legacy_probe_has_explicit_unclassified_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(provider_status, "STATUS_PATH", tmp_path / "status.json")
    provider_status.save_probe(stac_reachable=True, asset_access_ready=False, error=True)
    status = provider_status.status_with_probe(
        CopernicusDataSpaceAdapter(enabled=True, config=config(True, "access-test", "secret-test")).healthcheck()
    )
    assert status["last_probe"]["error_code"] == "UNCLASSIFIED_PREVIOUS_FAILURE"


def test_test_aoi_is_not_a_canonical_entity_or_scientific_artifact():
    assert TEST_AOI["type"] == "Polygon"
    assert "entity_iri" not in TEST_AOI
    assert "source_asset_id" not in TEST_AOI


def test_stac_search_uses_confirmed_timestamp_interval_and_one_result():
    def handler(request):
        assert request.url.host == "stac.dataspace.copernicus.eu"
        payload = json.loads(request.content)
        assert payload["datetime"] == "2025-05-01T00:00:00Z/2025-05-10T23:59:59Z"
        assert payload["limit"] == 1
        return httpx.Response(200, json={"features": [{
            "id": "scene-test", "collection": "sentinel-2-l2a",
            "bbox": [14, 50, 15, 51], "geometry": scene().geometry,
            "properties": {"datetime": "2025-05-09T10:00:00Z", "eo:cloud_cover": 10},
            "assets": {"B03_10m": {"href": scene().assets["B03_10m"].href},
                       "B08_10m": {"href": scene().assets["B08_10m"].href}},
        }]})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = CopernicusDataSpaceAdapter(client, enabled=True, config=config(True))
    assert len(adapter.search_scenes(TEST_AOI, "2025-05-01", "2025-05-10", limit=1)) == 1
