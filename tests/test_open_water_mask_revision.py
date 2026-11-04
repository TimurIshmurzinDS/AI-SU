"""Real small-raster regression: saved reports must never drift to revised masks."""
from functools import partial
import io
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
import pytest

from backend.auth.dependencies import get_current_user
from backend.eo import archive_analysis as analysis, archive_jobs as jobs
from backend.eo.routes import router
from backend.eo.test_archive_analysis import Archive, create, reader


def dry_reader(source, tile):
    pixels = reader(source, tile)
    pixels["nir"][:] = .4
    pixels["scl"][:] = 4
    return pixels


@pytest.fixture
def revisions(tmp_path):
    old_root, new_root = tmp_path / "old", tmp_path / "revised"
    old = create(old_root, start="2024-05-01", end="2024-05-31")
    revised = create(new_root, start="2024-05-01", end="2024-05-31")
    assert old.name == revised.name  # The immutable plan alone names a job.
    jobs.run_job(old, archive=Archive(), reader=reader)
    jobs.run_job(revised, archive=Archive(), reader=dry_reader)
    before = analysis.analyze_archive_surface_area(analysis.BALKHASH_ENTITY_ID,
        "2024-05-01", "2024-05-31", root=old_root)
    after = analysis.analyze_archive_surface_area(analysis.BALKHASH_ENTITY_ID,
        "2024-05-01", "2024-05-31", root=new_root)
    assert before["series"][0]["monthly"][0]["area_km2"] > 0
    assert after["series"][0]["monthly"][0]["area_km2"] == 0
    return old_root, new_root, before, after


def client_for(root, monkeypatch):
    monkeypatch.setattr(analysis, "render_target_mask_png",
                        partial(analysis.render_target_mask_png, root=root))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: object()
    return TestClient(app)


def test_saved_old_mask_is_rejected_after_a_valid_revision_not_silently_replaced(revisions, monkeypatch):
    old_root, new_root, before, after = revisions
    tile = before["series"][0]["observations"][0]["mask_tiles"][0]
    changed = after["series"][0]["observations"][0]["mask_tiles"][0]
    assert tile["sha256"] != changed["sha256"]
    # A valid replacement is NOT simple file corruption: both publications verify.
    jobs.load_published_result(next(old_root.glob("open-s2-*")), verify_masks=True)
    jobs.load_published_result(next(new_root.glob("open-s2-*")), verify_masks=True)
    route = tile["url"].split("?", 1)[0]
    with client_for(new_root, monkeypatch) as client:
        old_response = client.get(route, params={"sha256": tile["sha256"]})
        assert old_response.status_code == 409
        assert old_response.json()["detail"] == "FULL_EXTENT_MASK_REVISION_MISMATCH"
        assert old_response.headers["cache-control"] == "no-store"
        current = client.get(route, params={"sha256": changed["sha256"]})
        assert current.status_code == 200
        with Image.open(io.BytesIO(current.content)) as png:
            assert png.getchannel("A").getextrema() == (0, 0)


def test_analysis_urls_bind_the_target_tiff_checksum_not_the_png_hash(revisions, monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    old_root, _, before, _ = revisions
    tile = before["series"][0]["observations"][0]["mask_tiles"][0]
    assert parse_qs(urlsplit(tile["url"]).query) == {"sha256": [tile["sha256"]]}
    with client_for(old_root, monkeypatch) as client:
        response = client.get(tile["url"], params={"sha256": tile["sha256"], "palette": "orange"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, max-age=3600"
        with Image.open(io.BytesIO(response.content)) as png:
            assert png.getchannel("A").getextrema()[1] > 0


def test_legacy_unpinned_requests_remain_available_but_not_cacheable(revisions, monkeypatch):
    old_root, _, before, _ = revisions
    tile = before["series"][0]["observations"][0]["mask_tiles"][0]
    with client_for(old_root, monkeypatch) as client:
        response = client.get(tile["url"].split("?", 1)[0])
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        for checksum in ("", "wrong", "A" * 64, "a" * 63):
            assert client.get(tile["url"].split("?", 1)[0], params={"sha256": checksum}).status_code == 422


def test_duplicate_pins_cannot_hide_a_conflicting_or_malformed_saved_checksum(revisions, monkeypatch):
    old_root, _, before, _ = revisions
    tile = before["series"][0]["observations"][0]["mask_tiles"][0]
    route = tile["url"].split("?", 1)[0]
    with client_for(old_root, monkeypatch) as client:
        for first in ("invalid", "b" * 64, tile["sha256"]):
            response = client.get(route, params=[("sha256", first), ("sha256", tile["sha256"])])
            assert response.status_code == 422


def test_atomic_replacement_after_read_cannot_change_the_verified_pixel_snapshot(revisions, monkeypatch):
    old_root, new_root, before, _ = revisions
    series = before["series"][0]
    tile = series["observations"][0]["mask_tiles"][0]
    job = series["job_id"]
    target = old_root / job / "months/2024-05" / f"{tile['tile_id']}.target.tif"
    revised = new_root / job / "months/2024-05" / target.name
    pending = target.with_suffix(".replacement.tif")
    pending.write_bytes(revised.read_bytes())
    original_open, replaced = Path.open, []

    class ReplaceAfterSnapshot:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self.stream.__enter__()

        def __exit__(self, *args):
            result = self.stream.__exit__(*args)
            os.replace(pending, target)
            replaced.append(True)
            return result

    def open_with_concurrent_writer(path, mode="r", *args, **kwargs):
        stream = original_open(path, mode, *args, **kwargs)
        if path == target and mode == "rb" and not replaced:
            return ReplaceAfterSnapshot(stream)
        return stream

    monkeypatch.setattr(Path, "open", open_with_concurrent_writer)
    with client_for(old_root, monkeypatch) as client:
        response = client.get(tile["url"], params={"sha256": tile["sha256"]})
        assert replaced == [True]  # The competing writer really ran.
        assert response.status_code == 200
        with Image.open(io.BytesIO(response.content)) as png:
            assert png.getchannel("A").getextrema()[1] > 0  # Original water, never revised dry pixels.
