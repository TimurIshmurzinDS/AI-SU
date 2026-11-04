import copy
import hashlib
import importlib
import json

import numpy as np
import pytest
import rasterio
import httpx
from affine import Affine

from backend.eo.open_archive import normalize_open_scene
from backend.eo.test_open_archive import item
from backend.eo import archive_jobs, open_archive


def module():
    return importlib.import_module("backend.eo.source_radiometry")


def raster_pair(tmp_path, difference=1000, shifted_grid=False):
    original, converted = tmp_path / "original.tif", tmp_path / "converted.tif"
    for path, value, shift in ((original, 2500, 0), (converted, 2500 - difference, int(shifted_grid))):
        with rasterio.open(path, "w", driver="GTiff", width=16, height=16, count=1,
                           dtype="uint16", crs="EPSG:32643",
                           transform=Affine(10, 0, 300000 + shift, 0, -10, 5100000)) as dst:
            dst.write(np.full((16, 16), value, dtype="uint16"), 1)
    return original, converted


def ambiguous_item():
    raw = item()
    raw["properties"]["earthsearch:boa_offset_applied"] = False
    raw["properties"]["s2:product_uri"] = "S2B_MSIL2A_20240731T060000_N0510_R091_T43TDK_20240731T080000.SAFE"
    for name, band in (("green", "B03"), ("nir", "B08")):
        raw["assets"][name + "-jp2"] = {
            "href": f"s3://sentinel-s2-l2a/tiles/43/T/DK/2024/7/31/0/R10m/{band}.jp2"}
    return raw


def evidence(tmp_path, raw=None, difference=1000):
    raw = raw or ambiguous_item()
    a, b = raster_pair(tmp_path, difference)
    with rasterio.open(a) as original, rasterio.open(b) as converted:
        probe = module().probe_band(original, converted)
    return {"schema": "earth-search-radiometry-evidence/v1", "scene_id": raw["id"],
            "metadata_sha256": hashlib.sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "product_uri": raw["properties"]["s2:product_uri"],
            "original_product_name": raw["properties"]["s2:product_uri"].removesuffix(".SAFE"),
            "tile_info_url": "https://roda.sentinel-hub.com/sentinel-s2-l2a/tiles/43/T/DK/2024/7/31/0/tileInfo.json",
            "tile_info_sha256": "0" * 64,
            "bands": {name: {**copy.deepcopy(probe), "cog_href": raw["assets"][name]["href"],
                              "original_href": "https://sentinel-s2-l2a.s3.amazonaws.com/tiles/43/T/DK/2024/7/31/0/R10m/" + band + ".jp2"}
                      for name, band in (("green", "B03"), ("nir", "B08"))}}


@pytest.mark.parametrize("field", ["grid", "window", "coordinate", "hash", "count", "crs", "resolution"])
def test_checksum_consistent_but_structurally_invalid_evidence_cannot_authorize_source(tmp_path, field):
    raw = ambiguous_item()
    checked = evidence(tmp_path, raw)
    record = checked["bands"]["green"]
    if field == "grid":
        record.pop("grid")
    elif field == "window":
        record["window"][0] = -1
    elif field == "coordinate":
        record["samples"][0]["row"] = -1
    elif field == "hash":
        record["cog_patch_sha256"] = "not-a-checksum"
    elif field == "count":
        record["valid_window_pixels"] = 2
    elif field == "crs":
        record["grid"]["crs"] = "EPSG:4326"
    else:
        record["grid"]["transform"][0] = 30
    registry = tmp_path / "bad-evidence"
    archive_jobs._atomic_json(registry / "records" / (checked["metadata_sha256"] + ".json"), checked)
    with pytest.raises(ValueError, match="EVIDENCE"):
        module().load_evidence(registry, raw)


@pytest.mark.parametrize("difference,offset", [(0, -.1), (1000, 0)])
def test_same_native_grid_derives_offset_from_real_bytes(tmp_path, difference, offset):
    raw = ambiguous_item()
    checked = evidence(tmp_path, raw, difference)
    assert module().validated_offsets(raw, checked) == {"green": offset, "nir": offset}


def test_different_native_grids_are_not_compared_by_array_index(tmp_path):
    a, b = raster_pair(tmp_path, shifted_grid=True)
    with rasterio.open(a) as original, rasterio.open(b) as converted:
        with pytest.raises(ValueError, match="GRID"):
            module().probe_band(original, converted)


def test_unexpected_translation_does_not_invent_calibration(tmp_path):
    a, b = raster_pair(tmp_path, difference=900)
    with rasterio.open(a) as original, rasterio.open(b) as converted:
        with pytest.raises(ValueError, match="TRANSLATION"):
            module().probe_band(original, converted)


def test_documented_clipped_floor_does_not_hide_verified_translation(tmp_path):
    a, b = raster_pair(tmp_path)
    with rasterio.open(a, "r+") as original, rasterio.open(b, "r+") as converted:
        raw, cog = original.read(1), converted.read(1)
        raw[0, :3] = [1, 352, 1000]
        cog[0, :3] = 1
        original.write(raw, 1)
        converted.write(cog, 1)
    with rasterio.open(a) as original, rasterio.open(b) as converted:
        probe = module().probe_band(original, converted)
    assert probe["difference_dn"] == 1000
    assert probe["clipped_window_pixels"] == 3
    assert probe["calibration_unclipped_pixels"] == 61
    assert all(s["original_dn"] - s["cog_dn"] == 1000 for s in probe["samples"])


def test_all_clipped_pixels_cannot_prove_a_translation(tmp_path):
    a, b = raster_pair(tmp_path)
    with rasterio.open(a, "r+") as original, rasterio.open(b, "r+") as converted:
        original.write(np.full((16, 16), 587, dtype="uint16"), 1)
        converted.write(np.ones((16, 16), dtype="uint16"), 1)
    with rasterio.open(a) as original, rasterio.open(b) as converted:
        with pytest.raises(ValueError, match="INSUFFICIENT_VALID_PIXELS"):
            module().probe_band(original, converted)


def test_floor_label_cannot_excuse_a_wrong_nonclipped_value(tmp_path):
    a, b = raster_pair(tmp_path)
    with rasterio.open(a, "r+") as original, rasterio.open(b, "r+") as converted:
        raw, cog = original.read(1), converted.read(1)
        raw[0, 0], cog[0, 0] = 1200, 1
        original.write(raw, 1)
        converted.write(cog, 1)
    with rasterio.open(a) as original, rasterio.open(b) as converted:
        with pytest.raises(ValueError, match="TRANSLATION"):
            module().probe_band(original, converted)


@pytest.mark.parametrize("change", ["metadata", "product", "path", "samples"])
def test_evidence_cannot_authorize_another_source_or_unchecked_translation(tmp_path, change):
    raw = ambiguous_item()
    checked = evidence(tmp_path, raw)
    if change == "metadata":
        raw["properties"]["eo:cloud_cover"] = 99
    elif change == "product":
        checked["original_product_name"] = "different-product"
    elif change == "path":
        checked["bands"]["green"]["original_href"] = "https://evil.example/B03.jp2"
    else:
        checked["bands"]["green"]["samples"][0]["original_dn"] += 5
    with pytest.raises(ValueError, match="EVIDENCE"):
        module().validated_offsets(raw, checked)


def test_only_bound_evidence_allows_an_ambiguous_scene(tmp_path):
    raw = ambiguous_item()
    checked = evidence(tmp_path, raw)
    with pytest.raises(ValueError, match="VERIFICATION_REQUIRED"):
        normalize_open_scene(raw)
    normalized = normalize_open_scene(raw, radiometry_evidence=checked)
    assert normalized["bands"]["green"]["offset"] == 0
    assert normalized["radiometry_evidence"] == checked
    assert normalized["raw_metadata"] == raw


@pytest.mark.parametrize("tampered", [False, True])
def test_discovery_uses_only_checksum_verified_source_registry(tmp_path, tampered):
    raw = ambiguous_item()
    checked = evidence(tmp_path, raw)
    record = tmp_path / "registry/records" / (checked["metadata_sha256"] + ".json")
    archive_jobs._atomic_json(record, checked)
    if tampered:
        document = json.loads(record.read_text())
        document["product_uri"] = "tampered"
        record.write_text(json.dumps(document))
    def respond(_request):
        return httpx.Response(200, json={"features": [raw], "links": []})
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        archive = open_archive.OpenArchive(client=client, radiometry_root=tmp_path / "registry")
        result = archive.discover(raw["geometry"], "2024-07-01", "2024-07-31")
    assert len(result["scenes"]) == (0 if tampered else 1)
    if tampered:
        assert len(result["rejected"]) == 1
    else:
        assert result["scenes"][0]["bands"]["green"]["offset"] == 0
        assert result["scenes"][0]["radiometry_evidence"]["metadata_sha256"] == checked["metadata_sha256"]
