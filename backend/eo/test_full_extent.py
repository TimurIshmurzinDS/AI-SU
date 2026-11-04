import numpy as np
import pytest
from pyproj import Transformer
from shapely.geometry import box, mapping, shape
from shapely.ops import transform, unary_union

from backend.eo import full_extent as full


def test_thread_local_source_cache_reuses_and_closes_lru_entries():
    full._clear_source_cache()
    opened = []

    class Source:
        closed = False

        def __init__(self, key):
            self.key = key

        def close(self):
            self.closed = True

    def opener(key):
        source = Source(key)
        opened.append(source)
        return source

    first = full._cached_source("a", lambda: opener("a"), max_entries=2)
    assert full._cached_source("a", lambda: opener("a"), max_entries=2) is first
    second = full._cached_source("b", lambda: opener("b"), max_entries=2)
    full._cached_source("c", lambda: opener("c"), max_entries=2)
    assert first.closed is True
    assert second.closed is False
    full._discard_cached_source("b")
    assert second.closed is True
    assert full._cached_source("b", lambda: opener("b2"), max_entries=2) is not second
    full._clear_source_cache()


def plan_for_square(size=120):
    backward = Transformer.from_crs("EPSG:6933", "EPSG:4326", always_xy=True).transform
    return mapping(transform(backward, box(7_000_000, 5_100_000, 7_000_000 + size, 5_100_000 + size)))


def test_full_aoi_is_partitioned_without_overlap_and_keeps_original_geometry():
    geometry = plan_for_square(120)
    plan = full.plan_full_extent(geometry, resolution_m=30, tile_pixels=2)
    assert plan["scope"] == "FULL_REQUESTED_AOI"
    assert len(plan["tiles"]) >= 4
    boxes = [box(*tile["bounds_projected"]) for tile in plan["tiles"]]
    assert sum(polygon.area for polygon in boxes) == pytest.approx(unary_union(boxes).area)
    forward = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform
    assert unary_union(boxes).buffer(.00001).covers(transform(forward, shape(geometry)))
    assert plan["geometry"] == geometry
    assert plan["crs"] == "EPSG:6933"
    assert all(tile["width"] <= 2 and tile["height"] <= 2 for tile in plan["tiles"])


def test_holes_and_multipolygons_do_not_become_water_or_search_cells():
    from shapely.geometry import Polygon, MultiPolygon
    outer = box(7_000_000, 5_100_000, 7_000_180, 5_100_180)
    hole = box(7_000_030, 5_100_030, 7_000_150, 5_100_150)
    polygon = Polygon(outer.exterior.coords, [hole.exterior.coords])
    backward = Transformer.from_crs("EPSG:6933", "EPSG:4326", always_xy=True).transform
    plan = full.plan_full_extent(mapping(transform(backward, MultiPolygon([polygon]))), resolution_m=30, tile_pixels=1)
    assert any(not tile["inside_pixel_count"] for tile in plan["tiles"]) is False
    # Fractional boundary cells may increase touched-pixel count on an
    # unaligned grid. Area, not raw touched count, must exclude the hole.
    assert plan["rasterized_aoi_area_km2"] == pytest.approx((180 ** 2 - 120 ** 2) / 1_000_000)
    assert all(not hole.buffer(-.001).contains(box(*tile["bounds_projected"])) for tile in plan["tiles"])


def test_fractional_weights_ignore_zero_area_members_of_geometry_collections():
    from shapely.geometry import GeometryCollection, LineString
    geometry = GeometryCollection([box(0, 0, 15, 30), LineString([(30, 0), (30, 30)])])
    weights = full.pixel_weights({
        "geometry_projected": mapping(geometry), "transform": [30, 0, 0, 0, -30, 30],
        "height": 1, "width": 1,
    })
    assert weights.tolist() == [[.5]]


@pytest.mark.parametrize("resolution,tile_pixels", [(0, 100), (1, 100), (30, 0), (30, 3000)])
def test_unsafe_grid_requests_rejected(resolution, tile_pixels):
    with pytest.raises(ValueError):
        full.plan_full_extent(plan_for_square(), resolution_m=resolution, tile_pixels=tile_pixels)


def scene(identifier, cloud=0):
    return {"scene_id": identifier, "acquisition_datetime": "2024-07-15T06:00:00Z",
            "cloud_cover": cloud, "geometry": mapping(box(70, 40, 85, 50)), "metadata_sha256": identifier}


def tile():
    plan = full.plan_full_extent(plan_for_square(120), resolution_m=30, tile_pixels=2)
    return next(item for item in plan["tiles"] if item["full_pixel_count"] == 4)


def pixels(water=True, *, scl=None, valid=None):
    return {"green": np.full((2, 2), .2 if water else .05, dtype="float32"),
            "nir": np.full((2, 2), .05 if water else .2, dtype="float32"),
            "scl": np.full((2, 2), 6 if water else 4, dtype="uint8") if scl is None else np.asarray(scl, dtype="uint8"),
            "valid": np.ones((2, 2), dtype=bool) if valid is None else np.asarray(valid, dtype=bool)}


def test_overlapping_scenes_do_not_double_area_and_order_is_deterministic():
    first, later = scene("first", 0), scene("later", 90)
    reader = lambda source, _: pixels(water=source["scene_id"] == "first")
    a = full.composite_tile(tile(), [later, first], reader=reader)
    b = full.composite_tile(tile(), [first, later], reader=reader)
    assert a["summary"]["water_area_lower_km2"] == pytest.approx(.0036)
    assert a["summary"]["water_area_upper_km2"] == pytest.approx(.0036)
    assert a["summary"]["valid_pixel_fraction"] == 1
    np.testing.assert_array_equal(a["classification"], b["classification"])
    assert np.all(a["source_index"] == 1)


def test_used_scene_records_hash_of_exact_resampled_reader_windows():
    source = scene("source")
    base = full.composite_tile(tile(), [source], reader=lambda *_: pixels())
    repeated = full.composite_tile(tile(), [source], reader=lambda *_: pixels())
    changed = full.composite_tile(tile(), [source], reader=lambda *_: pixels(water=True) | {
        "green": np.full((2, 2), .3, dtype="float32")
    })

    base_source = base["summary"]["sources"][0]
    assert len(base_source["reader_window_sha256"]) == 64
    assert base_source["reader_window_sha256"] == repeated["summary"]["sources"][0]["reader_window_sha256"]
    assert base_source["reader_window_sha256"] != changed["summary"]["sources"][0]["reader_window_sha256"]


def test_tile_composite_never_reads_catalogue_scenes_outside_tile_geometry():
    inside, outside = scene("inside"), scene("outside")
    outside["geometry"] = mapping(box(0, 0, 1, 1))
    seen = []

    def reader(source, _tile):
        seen.append(source["scene_id"])
        return pixels()

    result = full.composite_tile(tile(), [outside, inside], reader=reader)
    assert seen == ["inside"]
    assert [item["scene_id"] for item in result["summary"]["sources"]] == ["inside"]


def test_transient_scene_read_failure_is_retried_and_recorded_as_recovered():
    calls = 0

    def transient_reader(source, target):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError("temporary remote range read failure")
        return pixels()

    result = full.composite_tile(tile(), [scene("transient")], reader=transient_reader)

    assert calls == 2
    assert result["summary"]["valid_pixel_fraction"] == 1
    assert result["summary"]["recovered_scenes"] == [{"scene_id": "transient", "attempts": 2}]
    assert result["summary"]["failed_scenes"] == []


def test_transient_scene_retry_closes_all_cached_sources_before_retrying():
    full._clear_source_cache()
    calls = 0

    class PoisonedSource:
        closed = False

        def close(self):
            self.closed = True

    poisoned = PoisonedSource()

    def transient_reader(source, target):
        nonlocal calls
        calls += 1
        if calls == 1:
            full._cached_source("poisoned-band", lambda: poisoned, max_entries=3)
            raise OSError("remote range read poisoned the scene cache")
        assert poisoned.closed is True
        return pixels()

    try:
        result = full.composite_tile(tile(), [scene("transient")], reader=transient_reader)
    finally:
        full._clear_source_cache()

    assert calls == 2
    assert result["summary"]["failed_scenes"] == []


def test_transient_scene_can_recover_on_third_clean_attempt():
    calls = 0

    def transient_reader(source, target):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise OSError("two consecutive transient range failures")
        return pixels()

    result = full.composite_tile(tile(), [scene("transient")], reader=transient_reader)

    assert calls == 3
    assert result["summary"]["recovered_scenes"] == [{"scene_id": "transient", "attempts": 3}]
    assert result["summary"]["failed_scenes"] == []


def test_failed_scene_retains_only_safe_stage_and_error_code():
    class DiagnosedReadError(OSError):
        pass

    error = DiagnosedReadError("secret-bearing signed URL must not be persisted")
    error.eo_diagnostic = {
        "success": False,
        "stage": "WINDOW_READ_B08",
        "error_type": "RasterioIOError",
        "error_code": "RASTER_WINDOW_READ_ERROR",
        "message": "Rasterio could not read the bounded window.",
        "http_status": 503,
        "unsafe_extra": "must be dropped",
    }

    def failing_reader(_source, _target):
        raise error

    result = full.composite_tile(tile(), [scene("diagnosed")], reader=failing_reader)

    assert result["summary"]["failed_scenes"] == [{
        "scene_id": "diagnosed",
        "error_type": "DiagnosedReadError",
        "attempts": 3,
        "stage": "WINDOW_READ_B08",
        "error_code": "RASTER_WINDOW_READ_ERROR",
        "http_status": 503,
    }]
    assert "secret-bearing" not in repr(result["summary"]["failed_scenes"])


def test_remote_reader_attaches_sanitized_open_diagnostic(monkeypatch):
    from rasterio.errors import RasterioIOError

    full._clear_source_cache()
    error = RasterioIOError("AccessDenied https://example.invalid/?secret=do-not-store")

    def failed_open(_href):
        raise error

    monkeypatch.setattr("rasterio.open", failed_open)
    source = scene("remote")
    source["bands"] = {
        key: {
            "href": (
                "https://sentinel-cogs.s3.us-west-2.amazonaws.com/"
                f"sentinel-s2-l2a-cogs/test/{key}.tif"
            ),
            "nodata": 0,
            "scale": 0.0001,
            "offset": 0.0,
        }
        for key in ("green", "nir", "scl")
    }

    with pytest.raises(RasterioIOError) as caught:
        full.read_scene_on_grid(source, tile())

    assert caught.value.eo_diagnostic == {
        "success": False,
        "stage": "RASTERIO_OPEN_B03",
        "error_type": "RasterioIOError",
        "error_code": "S3_ACCESS_DENIED",
        "message": "CDSE S3 denied access to the object.",
    }
    assert "secret=" not in repr(caught.value.eo_diagnostic)


def test_clouds_and_ice_are_unknown_not_dry_land():
    observation = pixels(scl=[[6, 9], [11, 4]])
    observation["green"][1, 1], observation["nir"][1, 1] = .05, .2
    result = full.composite_tile(tile(), [scene("a")], reader=lambda *_: observation)
    summary = result["summary"]
    assert summary["valid_pixels"] == 2
    assert summary["unknown_pixels"] == 2
    assert summary["cloud_unresolved_pixels"] == 1
    assert summary["ice_unresolved_pixels"] == 1
    assert summary["water_area_lower_km2"] == pytest.approx(.0009)
    assert summary["water_area_upper_km2"] == pytest.approx(.0027)
    assert summary["quality_state"] == "PARTIAL"
    assert "ICE_LIMITED" in summary["quality_flags"]


def test_all_ice_is_distinguished_from_generic_no_data_at_tile_and_aoi_level():
    plan = full.plan_full_extent(plan_for_square(120), resolution_m=30, tile_pixels=2)

    def frozen(_scene, item):
        dimensions = item["height"], item["width"]
        return {"green": np.full(dimensions, .2), "nir": np.full(dimensions, .05),
                "scl": np.full(dimensions, 11, dtype="uint8"), "valid": np.ones(dimensions, dtype=bool)}

    summaries = {}
    for item in plan["tiles"]:
        tile_summary = full.composite_tile(item, [scene("frozen")], reader=frozen)["summary"]
        assert tile_summary["water_area_km2"] is None
        assert tile_summary["quality_state"] == "ICE_LIMITED"
        summaries[item["tile_id"]] = tile_summary

    summary = full.summarize_full_extent(plan, summaries)
    assert summary["state"] == "ICE_LIMITED"
    assert summary["water_area_km2"] is None
    assert summary["ice_unresolved_area_km2"] > 0


def test_later_clear_observation_can_fill_an_earlier_cloud_without_overwriting_valid_pixels():
    first, later = scene("first", 0), scene("later", 90)
    result = full.composite_tile(tile(), [first, later], reader=lambda source, _: (
        pixels(scl=[[6, 9], [9, 9]]) if source["scene_id"] == "first" else pixels(water=False)))
    assert result["summary"]["water_pixels"] == 1
    assert result["summary"]["valid_pixels"] == 4
    np.testing.assert_array_equal(result["source_index"], [[1, 2], [2, 2]])


def test_empty_and_nonfinite_samples_never_produce_measured_zero():
    no_data = full.composite_tile(tile(), [], reader=lambda *_: pytest.fail("No scene must be read"))
    assert no_data["summary"]["water_area_km2"] is None
    assert no_data["summary"]["quality_state"] == "NO_DATA"
    source = pixels()
    source["green"][:] = np.nan
    result = full.composite_tile(tile(), [scene("a")], reader=lambda *_: source)
    assert result["summary"]["water_area_km2"] is None


def test_negative_corrected_water_reflectance_is_not_automatically_nodata():
    # Real open scene S2A_43TDK_20240731_0_L2A has green ~.09,
    # NIR ~-.058 after the declared scale/offset; raw DN is nonzero.
    observation = pixels()
    observation["green"][:] = .09
    observation["nir"][:] = -.058
    result = full.composite_tile(tile(), [scene("dark-water")], reader=lambda *_: observation)
    assert result["summary"]["valid_pixels"] == 4
    assert result["summary"]["water_area_km2"] == pytest.approx(.0036)
    assert result["summary"]["negative_reflectance_selected_pixels"] == 4
    assert result["summary"]["index_reflectance_policy"] == "CLAMP_NEGATIVE_TO_ZERO_FOR_NDWI_ONLY"
    np.testing.assert_allclose(observation["nir"], -.058)  # raw evidence unchanged


def test_both_nonpositive_reflectances_do_not_invent_water():
    observation = pixels()
    observation["green"][:] = -.04
    observation["nir"][:] = -.01
    result = full.composite_tile(tile(), [scene("too-dark")], reader=lambda *_: observation)
    assert result["summary"]["water_area_km2"] is None
    assert result["summary"]["valid_pixel_fraction"] == 0


def test_real_raster_alignment_masks_raw_nodata_before_offset(tmp_path):
    import rasterio
    from affine import Affine
    target = tile()
    scene_bands = {}
    for name, values in {"green": [[3000, 0], [3000, 3000]],
                         "nir": [[1500, 1500], [1500, 1500]], "scl": [[6, 6], [6, 6]]}.items():
        path = tmp_path / f"{name}.tif"
        with rasterio.open(path, "w", driver="GTiff", width=2, height=2, count=1,
                           dtype="uint16", crs=target["crs"], transform=Affine(*target["transform"]), nodata=0) as raster:
            raster.write(np.asarray(values, dtype="uint16"), 1)
        scene_bands[name] = {"href": str(path), "nodata": 0, "scale": 1 if name == "scl" else .0001,
                             "offset": 0 if name == "scl" else -.1}
    aligned = full.read_scene_on_grid({"bands": scene_bands}, target, allow_local=True)
    np.testing.assert_array_equal(aligned["valid"], [[True, False], [True, True]])
    assert aligned["green"][0, 0] == pytest.approx(.2)
    assert aligned["nir"][0, 0] == pytest.approx(.05)


def test_aggregating_partial_tiles_does_not_hide_unprocessed_tiles():
    plan = full.plan_full_extent(plan_for_square(120), resolution_m=30, tile_pixels=2)
    result = full.composite_tile(plan["tiles"][0], [scene("a")], reader=lambda *_: pixels())
    summary = full.summarize_full_extent(plan, {plan["tiles"][0]["tile_id"]: result["summary"]})
    assert summary["state"] == "PARTIAL"
    assert summary["completed_tiles"] == 1
    assert summary["missing_tiles"] > 0
    assert summary["water_area_upper_km2"] > summary["water_area_lower_km2"]
    assert summary["unknown_area_km2"] >= summary["water_area_upper_km2"] - summary["water_area_lower_km2"] - 1e-9
    assert summary["unknown_pixels"] >= sum(tile["inside_pixel_count"] for tile in plan["tiles"] if tile["tile_id"] not in {plan["tiles"][0]["tile_id"]})


def test_full_extent_summary_retains_unique_scene_provenance_and_quality_totals():
    plan = full.plan_full_extent(plan_for_square(120), resolution_m=30, tile_pixels=2)

    def full_water(_scene, item):
        dimensions = item["height"], item["width"]
        return {"green": np.full(dimensions, .2), "nir": np.full(dimensions, .05),
                "scl": np.full(dimensions, 6, dtype="uint8"), "valid": np.ones(dimensions, dtype=bool)}

    summaries = {
        item["tile_id"]: full.composite_tile(item, [scene("same-scene")], reader=full_water)["summary"]
        for item in plan["tiles"]
    }

    summary = full.summarize_full_extent(plan, summaries)

    assert summary["state"] == "COMPLETE"
    assert summary["water_area_km2"] == pytest.approx(summary["water_area_lower_km2"])
    assert summary["water_area_upper_km2"] == pytest.approx(summary["water_area_lower_km2"])
    assert summary["water_pixels"] == sum(item["water_pixels"] for item in summaries.values())
    assert summary["cloud_unresolved_pixels"] == 0
    assert summary["ice_unresolved_pixels"] == 0
    assert len(summary["sources"]) == 1
    source = summary["sources"][0]
    assert source["scene_id"] == "same-scene"
    assert source["selected_pixels"] == summary["water_pixels"]
    assert source["acquisition_datetime"] == "2024-07-15T06:00:00Z"
    assert source["metadata_sha256"] == "same-scene"
    assert source["reader_window_schema"] == "ai-su-resampled-reader-window/v1"
    assert {item["tile_id"] for item in source["reader_windows"]} == set(summaries)
    assert all(item["sha256"] == summaries[item["tile_id"]]["sources"][0]["reader_window_sha256"]
               for item in source["reader_windows"])


def test_reference_seed_selects_connected_lake_across_tiles_and_excludes_neighbour_water():
    from affine import Affine
    backward = Transformer.from_crs("EPSG:6933", "EPSG:4326", always_xy=True).transform
    left, top, size = 7_000_000, 5_100_000, 30

    def target(tile_id, column, width=2):
        polygon = box(left + column * 2 * size, top - 2 * size,
                      left + column * 2 * size + width * size, top)
        return {
            "tile_id": tile_id, "crs": "EPSG:6933", "width": width, "height": 2,
            "transform": list(Affine(size, 0, polygon.bounds[0], 0, -size, top))[:6],
            "geometry_projected": mapping(polygon), "pixel_area_m2": size ** 2,
        }

    first, second = target("left", 0), target("right", 1, 3)
    reference = mapping(transform(backward, box(left, top - size, left + size, top)))
    result = full.associate_target_water([
        {"tile": first, "classification": np.array([[2, 2], [1, 1]], dtype="uint8")},
        {"tile": second, "classification": np.array([[2, 1, 1], [1, 1, 2]], dtype="uint8")},
    ], reference)

    assert result["state"] == "COMPLETE"
    assert result["target_water_area_km2"] == pytest.approx(3 * 900 / 1_000_000)
    assert result["candidate_water_area_km2"] == pytest.approx(4 * 900 / 1_000_000)
    assert result["excluded_disconnected_water_area_km2"] == pytest.approx(900 / 1_000_000)
    np.testing.assert_array_equal(result["masks"]["left"], [[True, True], [False, False]])
    np.testing.assert_array_equal(result["masks"]["right"], [[True, False, False], [False, False, False]])
