from __future__ import annotations

import hashlib
import json
import zipfile

import pytest

from scripts.replay_open_water_archive import plan_replay_batch, run_replay_batch


JOB = "open-s2-batch-test"
MONTHS = ["2024-05", "2024-06"]
PREFIX = f"AI-SU_OPEN_WATER/archive/{JOB}/"


def _signed(document):
    digest = hashlib.sha256(json.dumps(
        document, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()
    return {**document, "_sha256": digest}


def _archive(tmp_path, tile_count=2):
    path = tmp_path / "batch.zip"
    tiles = [{"tile_id": f"tile-{i}", "width": 2, "height": 2}
             for i in range(tile_count)]
    plan = _signed({
            "months": MONTHS, "grid": {"tiles": tiles},
        })
    plan_raw = json.dumps(plan).encode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(PREFIX + "plan.json", plan_raw)
        for month in MONTHS:
            archive.writestr(
                f"{PREFIX}months/{month}/result.json",
                json.dumps(_signed({
                    "job_id": JOB, "month": month,
                    "plan_sha256": hashlib.sha256(plan_raw).hexdigest(),
                    "summary": {"target_mask_tiles": [
                        {"tile_id": tile["tile_id"]} for tile in tiles
                    ]},
                })),
            )
            archive.writestr(
                f"{PREFIX}months/{month}/catalogue.json",
                json.dumps(_signed({"scenes": [{
                    "scene_id": f"scene-{i}",
                    "bands": {"green": {"href": (
                        "https://sentinel-cogs.s3.us-west-2.amazonaws.com/"
                        f"sentinel-s2-l2a-cogs/test/{i}/B03.tif"
                    )}},
                } for i in range(tile_count)]})),
            )
            for i in range(tile_count):
                archive.writestr(
                    f"{PREFIX}months/{month}/tile-{i}.json",
                    json.dumps(_signed({"summary": {
                        "tile_id": f"tile-{i}",
                        "sources": [{"scene_id": f"scene-{i}", "source_index": 1,
                                    "selected_pixels": 4}],
                    }})),
                )
    return path


def _receipt(job_id, month, archive_sha, tile_count=2):
    return {
        "status": "PASS", "archive_sha256": archive_sha,
        "job_id": job_id, "month": month,
        "expected_tiles": tile_count, "checked_tiles": tile_count,
        "classification_exact_tiles": tile_count,
        "source_index_exact_tiles": tile_count,
        "checked_pixels": 8, "scene_tile_links": 2,
        "replayed_sources": [
            {"tile_id": "tile-0", "scene_id": "scene-0", "source_index": 1,
             "selected_pixels": 4, "reader_window_sha256": "a" * 64},
            {"tile_id": "tile-1", "scene_id": "scene-1", "source_index": 1,
             "selected_pixels": 4, "reader_window_sha256": "b" * 64},
        ],
        "scientific_validation": "COMPUTED_UNVALIDATED",
    }


def test_plan_is_read_only_and_selects_oldest_months_with_explicit_tile_budget(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"

    plan = plan_replay_batch(archive, [JOB], output, max_months=1, max_tiles=2)

    assert plan["status"] == "PLANNED"
    assert plan["planned_month_count"] == 2
    assert plan["pending_month_count"] == 2
    assert plan["selected_months"] == [{"job_id": JOB, "month": "2024-05", "tiles": 2}]
    assert not output.exists()


def test_batch_resumes_from_first_unreceipted_month_without_overwriting(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    output.mkdir()
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    first = output / f"{JOB}-2024-05-full-month-source-replay.json"
    first.write_text(json.dumps(_receipt(JOB, "2024-05", archive_sha)), encoding="utf-8")
    calls = []

    def replay(path, job_id, month, *, max_tiles):
        calls.append((path, job_id, month, max_tiles))
        return _receipt(job_id, month, archive_sha)

    result = run_replay_batch(archive, [JOB], output, max_months=1,
                              max_tiles=2, replay_month=replay,
                              source_probe=lambda href: {"ok": True, "http_status": 206})

    assert calls == [(archive, JOB, "2024-06", 2)]
    assert result["completed_this_run"] == 1
    assert result["remaining_month_count"] == 0
    assert result["status"] == "PASS_COMPLETE"
    assert json.loads(first.read_text(encoding="utf-8"))["month"] == "2024-05"
    assert (output / f"{JOB}-2024-06-full-month-source-replay.json").is_file()


def test_batch_recognizes_valid_receipts_named_by_series_instead_of_job_id(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    output.mkdir()
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    prior = output / "balkhash-2024-05-full-month-source-replay.json"
    prior.write_text(json.dumps(_receipt(JOB, "2024-05", archive_sha)), encoding="utf-8")

    plan = plan_replay_batch(archive, [JOB], output, max_months=1, max_tiles=2)

    assert plan["completed_month_count"] == 1
    assert plan["pending_month_count"] == 1
    assert plan["selected_months"] == [{"job_id": JOB, "month": "2024-06", "tiles": 2}]


def test_batch_rejects_receipt_with_duplicate_link_instead_of_archived_source_link(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    output.mkdir()
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    receipt = _receipt(JOB, "2024-05", archive_sha)
    receipt["replayed_sources"][1] = dict(receipt["replayed_sources"][0])
    path = output / "balkhash-2024-05-full-month-source-replay.json"
    path.write_text(json.dumps(receipt), encoding="utf-8")

    with pytest.raises(ValueError, match="REPLAY_BATCH_EXISTING_RECEIPT_INVALID"):
        plan_replay_batch(archive, [JOB], output, max_months=1, max_tiles=2)


def test_batch_fails_closed_on_invalid_existing_receipt(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    output.mkdir()
    path = output / f"{JOB}-2024-05-full-month-source-replay.json"
    path.write_text("{not json", encoding="utf-8")
    original = path.read_bytes()

    with pytest.raises(ValueError, match="REPLAY_BATCH_EXISTING_RECEIPT_INVALID"):
        plan_replay_batch(archive, [JOB], output, max_months=1, max_tiles=2)

    assert path.read_bytes() == original


def test_batch_rejects_a_plan_over_tile_budget_before_any_replay(tmp_path):
    archive = _archive(tmp_path, tile_count=3)
    calls = []

    def replay(*args, **kwargs):
        calls.append(args)
        raise AssertionError("must reject before external source reads")

    with pytest.raises(ValueError, match="REPLAY_BATCH_TILE_BUDGET_EXCEEDED"):
        run_replay_batch(archive, [JOB], tmp_path / "receipts", max_months=1,
                         max_tiles=2, replay_month=replay)

    assert calls == []


def test_batch_never_allows_configured_tile_ceiling_above_200(tmp_path):
    archive = _archive(tmp_path)

    with pytest.raises(ValueError, match="REPLAY_BATCH_ARGUMENT_INVALID"):
        plan_replay_batch(archive, [JOB], tmp_path / "receipts", max_months=1,
                          max_tiles=201)


@pytest.mark.parametrize("mutation", ["pixels", "duplicate_link", "missing_link"])
def test_batch_rejects_inexact_fresh_receipt_before_publishing(tmp_path, mutation):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()

    def replay(path, job_id, month, *, max_tiles):
        receipt = _receipt(job_id, month, archive_sha)
        if mutation == "pixels":
            receipt["checked_pixels"] = 7
        elif mutation == "duplicate_link":
            receipt["replayed_sources"][1] = dict(receipt["replayed_sources"][0])
        else:
            receipt["replayed_sources"].pop()
        return receipt

    with pytest.raises(ValueError, match="REPLAY_BATCH_MONTH_REPLAY_INCOMPLETE"):
        run_replay_batch(
            archive, [JOB], output, max_months=1, max_tiles=2,
            replay_month=replay,
            source_probe=lambda href: {"ok": True, "http_status": 206},
        )

    assert not list(output.glob("*-full-month-source-replay.json"))


def test_batch_rejects_duplicate_or_unsafe_job_ids(tmp_path):
    archive = _archive(tmp_path)

    with pytest.raises(ValueError, match="REPLAY_BATCH_ARGUMENT_INVALID"):
        plan_replay_batch(archive, [JOB, JOB], tmp_path / "receipts", max_months=1, max_tiles=2)
    with pytest.raises(ValueError, match="REPLAY_BATCH_ARGUMENT_INVALID"):
        plan_replay_batch(archive, ["../escape"], tmp_path / "receipts", max_months=1, max_tiles=2)


def test_source_connectivity_failure_stops_batch_before_output_or_replay(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    probes = []
    replays = []

    def probe(href):
        probes.append(href)
        return {"ok": False, "error_code": "CONNECTION_ERROR", "http_status": None}

    def replay(*args, **kwargs):
        replays.append(args)
        raise AssertionError("GDAL replay must not start after failed preflight")

    with pytest.raises(ValueError, match="SOURCE_PREFLIGHT_FAILED"):
        run_replay_batch(archive, [JOB], output, max_months=1, max_tiles=2,
                         replay_month=replay, source_probe=probe)

    assert len(probes) == 1
    assert replays == []
    assert not output.exists()


def test_batch_rejects_parallel_worker_count_before_source_probe_or_replay(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"
    probes, replays = [], []

    with pytest.raises(ValueError, match="REPLAY_BATCH_WORKER_COUNT_INVALID"):
        run_replay_batch(
            archive, [JOB], output, max_months=1, max_tiles=2, workers=5,
            replay_month=lambda *args, **kwargs: replays.append(args),
            source_probe=lambda href: probes.append(href),
        )

    assert probes == []
    assert replays == []
    assert not output.exists()


def test_batch_does_not_publish_receipt_when_parallel_replay_raises(tmp_path):
    archive = _archive(tmp_path)
    output = tmp_path / "receipts"

    def fail_replay(*args, **kwargs):
        raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_READ_FAILURE:1")

    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_SOURCE_READ_FAILURE"):
        run_replay_batch(
            archive, [JOB], output, max_months=1, max_tiles=2, workers=2,
            replay_month=fail_replay,
            source_probe=lambda href: {"ok": True, "http_status": 206},
        )

    assert not list(output.glob("*-full-month-source-replay.json"))


def test_batch_does_not_publish_receipt_when_an_executor_tile_future_fails(tmp_path, monkeypatch):
    from scripts import audit_open_water_tile_replay as tile_replay

    archive = _archive(tmp_path)
    output = tmp_path / "receipts"

    def replay_tile(path, job_id, month, tile_id, **kwargs):
        if tile_id == "tile-0":
            raise ValueError("ARCHIVE_TILE_REPLAY_SOURCE_READ_FAILURE:1")
        return {
            "status": "PASS", "archive_sha256": "unused",
            "job_id": job_id, "month": month, "tile_id": tile_id,
            "checked_pixels": 4, "classification_exact_match": True,
            "source_index_exact_match": True,
            "replayed_sources": [{
                "scene_id": "scene-1", "source_index": 1, "selected_pixels": 4,
                "reader_window_sha256": "b" * 64,
            }],
            "scientific_validation": "COMPUTED_UNVALIDATED",
        }

    monkeypatch.setattr(tile_replay, "replay_archived_tile", replay_tile)
    with pytest.raises(ValueError, match="ARCHIVE_TILE_REPLAY_SOURCE_READ_FAILURE"):
        run_replay_batch(
            archive, [JOB], output, max_months=1, max_tiles=2, workers=2,
            source_probe=lambda href: {"ok": True, "http_status": 206},
        )

    assert not list(output.glob("*-full-month-source-replay.json"))
