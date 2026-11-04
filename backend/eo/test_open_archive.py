import copy

import httpx
import pytest
from shapely.geometry import box, mapping

from backend.eo import open_archive as archive


def item(identifier="s2-a", *, offset=-.1):
    base = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/43/T/DK/2024/7/scene/"
    return {"type": "Feature", "id": identifier, "collection": "sentinel-2-l2a",
            "geometry": mapping(box(74, 45, 76, 47)), "bbox": [74, 45, 76, 47],
            "properties": {"datetime": "2024-07-31T06:06:44.290000Z", "eo:cloud_cover": 3,
                           "proj:epsg": 32643, "s2:processing_baseline": "05.11", "earthsearch:boa_offset_applied": True},
            "assets": {name: {"href": base + filename, "type": "image/tiff; application=geotiff; profile=cloud-optimized",
                               "raster:bands": [{"nodata": 0, **({"scale": .0001, "offset": offset} if name != "scl" else {})}]}
                       for name, filename in [("green", "B03.tif"), ("nir", "B08.tif"), ("scl", "SCL.tif")]}}


def test_already_harmonized_cog_does_not_apply_original_offset_twice():
    normalized = archive.normalize_open_scene(item(offset=-.1))
    assert normalized["bands"]["green"]["scale"] == .0001
    # Same-product native JP2/COG evidence proves COG already lost1000DN.
    assert normalized["bands"]["green"]["offset"] == 0
    assert normalized["bands"]["green"]["declared_offset"] == -.1
    assert normalized["bands"]["green"]["nodata"] == 0
    assert normalized["acquisition_datetime"] == "2024-07-31T06:06:44.290000Z"
    assert normalized["requires_credentials"] is False
    unchanged = archive.normalize_open_scene(item(offset=0))
    assert unchanged["bands"]["green"]["offset"] == 0
    assert unchanged["radiometry_fingerprint"] != normalized["radiometry_fingerprint"]


@pytest.mark.parametrize("applied", [False, None])
def test_ambiguous_nonzero_offset_requires_source_verification(applied):
    payload = item()
    payload["properties"]["earthsearch:boa_offset_applied"] = applied
    with pytest.raises(ValueError, match="RADIOMETRY_VERIFICATION_REQUIRED"):
        archive.normalize_open_scene(payload)


def test_corrected_dark_water_is_not_rejected_as_both_bands_nonpositive():
    normalized = archive.normalize_open_scene(item())
    green = 500 * normalized["bands"]["green"]["scale"] + normalized["bands"]["green"]["offset"]
    nir = 300 * normalized["bands"]["nir"]["scale"] + normalized["bands"]["nir"]["offset"]
    assert green == pytest.approx(.05)
    assert nir == pytest.approx(.03)
    assert (green - nir) / (green + nir) == pytest.approx(.25)


@pytest.mark.parametrize("href", ["https://evil.example/B03.tif", "http://sentinel-cogs.s3.us-west-2.amazonaws.com/file.tif",
    "https://sentinel-cogs.s3.us-west-2.amazonaws.com.evil.example/file.tif", "s3://requester-pays/file.tif",
    "https://sentinel-cogs.s3.us-west-2.amazonaws.com/file.tif?token=secret", "https://user:password@sentinel-cogs.s3.us-west-2.amazonaws.com/file.tif"])
def test_private_untrusted_or_query_asset_urls_rejected(href):
    payload = item()
    payload["assets"]["green"]["href"] = href
    with pytest.raises(ValueError, match="ASSET"):
        archive.normalize_open_scene(payload)


@pytest.mark.parametrize("field,value", [("scale", None), ("scale", float("nan")), ("scale", 0), ("offset", None), ("nodata", None)])
def test_missing_or_invalid_calibration_is_not_guessed(field, value):
    payload = item()
    payload["assets"]["green"]["raster:bands"][0][field] = value
    with pytest.raises(ValueError, match="CALIBRATION"):
        archive.normalize_open_scene(payload)


def test_pagination_keeps_request_window_and_deduplicates_source_scenes():
    requests = []
    def handle(request):
        import json
        body = json.loads(request.content)
        requests.append(body)
        if "next" not in body:
            return httpx.Response(200, json={"features": [item()], "links": [{
                "rel": "next", "href": archive.SEARCH_URL, "method": "POST", "merge": True, "body": {"next": "cursor-1"}}]})
        assert body["datetime"] == "2024-07-01T00:00:00Z/2024-07-31T23:59:59Z"
        return httpx.Response(200, json={"features": [item(), item("s2-b")], "links": []})
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(handle)))
    result = client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31")
    assert result["state"] == "COMPLETE"
    assert len(requests) == 2
    assert [scene["scene_id"] for scene in result["scenes"]] == ["s2-a", "s2-b"]
    assert result["duplicate_count"] == 1


def test_transient_catalogue_connection_failure_is_retried_with_a_bound(monkeypatch):
    requests = []
    monkeypatch.setattr(archive.time, "sleep", lambda _seconds: None)

    def handle(request):
        requests.append(request)
        if len(requests) < 3:
            raise httpx.ConnectError("temporary socket refusal", request=request)
        return httpx.Response(200, json={"features": [item()], "links": []})

    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(handle)))
    result = client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31")

    assert len(requests) == 3
    assert result["request_attempt_count"] == 3
    assert result["transient_retry_count"] == 2
    assert [scene["scene_id"] for scene in result["scenes"]] == ["s2-a"]


def test_discovery_budget_returns_partial_not_false_complete():
    def handle(request):
        return httpx.Response(200, json={"features": [item()], "links": [{"rel": "next", "method": "POST", "href": archive.SEARCH_URL, "body": {"next": "more"}}]})
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(handle)))
    result = client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31", max_pages=1)
    assert result["state"] == "PARTIAL"
    assert result["next_request"]["body"]["next"] == "more"
    assert "DISCOVERY_BUDGET_REACHED" in result["blockers"]


def test_pagination_never_follows_foreign_links():
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={"features": [], "links": [{"rel": "next", "href": "http://127.0.0.1/admin"}]}))))
    with pytest.raises(ValueError, match="PAGINATION"):
        client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31")


def test_partial_scene_metadata_does_not_silently_disappear():
    invalid = copy.deepcopy(item("s2-b"))
    invalid["assets"].pop("scl")
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={"features": [item(), invalid], "links": []}))))
    result = client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31")
    assert len(result["scenes"]) == 1
    assert result["rejected"] == [{"scene_id": "s2-b", "reason": "OPEN_REQUIRED_COG_BANDS_MISSING"}]


@pytest.mark.parametrize("failure", ["radiometry", "missing_band"])
def test_bbox_only_scene_outside_exact_aoi_does_not_poison_catalogue(failure):
    from shapely.geometry import MultiPolygon
    # Both small AOI pieces lie inside one transport bbox; the bad scene is
    # between them, inside that bbox but outside the actual requested polygon.
    geometry = mapping(MultiPolygon([box(74, 45, 74.2, 45.2), box(75.8, 46.8, 76, 47)]))
    outside = copy.deepcopy(item("outside"))
    outside["geometry"] = mapping(box(74.5, 45.5, 75, 46))
    outside["bbox"] = [74.5, 45.5, 75, 46]
    if failure == "radiometry":
        outside["properties"]["earthsearch:boa_offset_applied"] = False
    else:
        outside["assets"].pop("scl")
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={"features": [item(), outside], "links": []}))))
    result = client.discover(geometry, "2024-07-01", "2024-07-31")
    assert result["state"] == "COMPLETE"
    assert result["rejected"] == []
    assert [s["scene_id"] for s in result["scenes"]] == ["s2-a"]
    assert result["excluded_outside_aoi_count"] == 1


def test_invalid_footprint_is_not_silently_discarded_as_outside_aoi():
    invalid = item("invalid-footprint")
    invalid["geometry"] = {"type": "Polygon", "coordinates": []}
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={"features": [invalid], "links": []}))))
    result = client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31")
    assert result["rejected"] == [{"scene_id": "invalid-footprint", "reason": "OPEN_INVALID_SCENE_SPACE_TIME"}]


def test_impossible_wgs84_footprint_is_not_waived_as_bbox_only():
    invalid = item("impossible-footprint")
    invalid["geometry"] = mapping(box(190, 45, 191, 46))
    client = archive.OpenArchive(client=httpx.Client(transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={"features": [invalid], "links": []}))))
    result = client.discover(mapping(box(74, 45, 76, 47)), "2024-07-01", "2024-07-31")
    assert result["rejected"] == [{"scene_id": "impossible-footprint", "reason": "OPEN_INVALID_SCENE_SPACE_TIME"}]


def test_source_snapshots_differ_when_calibration_changes():
    first, second = item(), item()
    second["assets"]["green"]["raster:bands"][0]["offset"] = 0
    assert archive.normalize_open_scene(first)["metadata_sha256"] != archive.normalize_open_scene(second)["metadata_sha256"]
