"""Run bounded, resumable raw-source replays for an immutable open-water ZIP."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import zipfile

from backend.eo.open_archive import safe_open_asset
from scripts.audit_open_water_source_lineage import JOB_ID, MONTH, PREFIX, _verified_json
from scripts.audit_open_water_tile_replay import replay_archived_month, write_receipt


TILE_ID = re.compile(r"tile-[A-Za-z0-9_-]{1,80}\Z")
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
PREFLIGHT_MAX_SOURCES = 3


def _http_range_probe(href: str) -> dict:
    """Read at most one byte from an allowlisted COG to fail fast on outages."""
    if not safe_open_asset(href):
        return {"ok": False, "error_code": "SOURCE_URL_NOT_ALLOWLISTED", "http_status": None}
    try:
        request = Request(href, headers={"Range": "bytes=0-0"}, method="GET")
        with urlopen(request, timeout=8) as response:
            status = response.status
            first_byte = response.read(1)
        if status != 206 or len(first_byte) != 1:
            return {"ok": False, "error_code": "RANGE_PROBE_INVALID_RESPONSE",
                    "http_status": status}
        return {"ok": True, "error_code": None, "http_status": status}
    except HTTPError as exc:
        return {"ok": False, "error_code": "HTTP_ERROR", "http_status": exc.code}
    except URLError as exc:
        code = "TIMEOUT" if isinstance(exc.reason, TimeoutError) else "NETWORK_ERROR"
        return {"ok": False, "error_code": code, "http_status": None}
    except TimeoutError:
        return {"ok": False, "error_code": "TIMEOUT", "http_status": None}
    except OSError:
        return {"ok": False, "error_code": "NETWORK_ERROR", "http_status": None}


def _preflight_archive_sources(archive_path: Path, job_id: str, month: str, *,
                               source_probe=None) -> dict:
    """Check up to three archived B03 COG endpoints without exposing their URLs."""
    probe = source_probe or _http_range_probe
    month_root = f"{PREFIX}{job_id}/months/{month}/"
    with zipfile.ZipFile(archive_path) as archive:
        catalogue, _ = _verified_json(archive, month_root + "catalogue.json")
        scenes = catalogue.get("scenes")
        if not isinstance(scenes, list):
            raise ValueError("SOURCE_PREFLIGHT_CATALOGUE_INVALID")
        by_id = {row.get("scene_id"): row for row in scenes if isinstance(row, dict)}
        scene_ids = []
        plan, _ = _verified_json(archive, f"{PREFIX}{job_id}/plan.json")
        tiles = (plan.get("grid") or {}).get("tiles")
        if not isinstance(tiles, list):
            raise ValueError("SOURCE_PREFLIGHT_PLAN_INVALID")
        for tile in tiles:
            tile_id = tile.get("tile_id") if isinstance(tile, dict) else None
            if not isinstance(tile_id, str):
                raise ValueError("SOURCE_PREFLIGHT_PLAN_INVALID")
            metadata, _ = _verified_json(archive, month_root + tile_id + ".json")
            sources = (metadata.get("summary") or {}).get("sources")
            if not isinstance(sources, list):
                raise ValueError("SOURCE_PREFLIGHT_TILE_METADATA_INVALID")
            for source in sources:
                scene_id = source.get("scene_id") if isinstance(source, dict) else None
                if not isinstance(scene_id, str) or scene_id not in by_id:
                    raise ValueError("SOURCE_PREFLIGHT_SCENE_INVALID")
                if scene_id not in scene_ids:
                    scene_ids.append(scene_id)
        hrefs = []
        for scene_id in scene_ids:
            green = (by_id[scene_id].get("bands") or {}).get("green")
            href = green.get("href") if isinstance(green, dict) else None
            if not isinstance(href, str) or not safe_open_asset(href):
                raise ValueError("SOURCE_PREFLIGHT_ASSET_INVALID")
            if href not in hrefs:
                hrefs.append(href)
            if len(hrefs) == PREFLIGHT_MAX_SOURCES:
                break
    if not hrefs:
        raise ValueError("SOURCE_PREFLIGHT_NO_REFERENCED_SCENES")
    checked = []
    for href in hrefs:
        result = probe(href)
        if not isinstance(result, dict) or result.get("ok") is not True:
            error_code = result.get("error_code") if isinstance(result, dict) else None
            if not isinstance(error_code, str) or not re.fullmatch(r"[A-Z0-9_]{1,64}", error_code):
                error_code = "PROBE_FAILED"
            status = result.get("http_status") if isinstance(result, dict) else None
            if type(status) is not int or not 100 <= status <= 599:
                status = None
            raise ValueError(f"SOURCE_PREFLIGHT_FAILED:{error_code}:HTTP_{status or 'NONE'}")
        checked.append(href)
    return {"status": "PASS", "checked_sources": len(checked),
            "hosts": sorted({urlparse(href).hostname for href in checked})}


def _archive_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _validate_args(archive_path: Path, job_ids: list[str], output_dir: Path,
                   max_months: int, max_tiles: int) -> None:
    if (not Path(archive_path).is_file() or not job_ids
            or len(job_ids) != len(set(job_ids))
            or any(not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id)
                   for job_id in job_ids)
            or type(max_months) is not int or not 1 <= max_months <= 333
            or type(max_tiles) is not int or not 1 <= max_tiles <= 200
            or (Path(output_dir).exists() and not Path(output_dir).is_dir())):
        raise ValueError("REPLAY_BATCH_ARGUMENT_INVALID")


def _existing_receipt(path: Path, *, archive_sha256: str, job_id: str,
                      month: str, expected: dict) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("REPLAY_BATCH_EXISTING_RECEIPT_INVALID")
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
        sources = receipt.get("replayed_sources")
        links = receipt.get("scene_tile_links")
        valid = (
            isinstance(receipt, dict)
            and receipt.get("status") == "PASS"
            and receipt.get("archive_sha256") == archive_sha256
            and receipt.get("job_id") == job_id
            and receipt.get("month") == month
            and receipt.get("scientific_validation") == "COMPUTED_UNVALIDATED"
            and receipt.get("expected_tiles") == expected["tiles"]
            and receipt.get("checked_tiles") == expected["tiles"]
            and receipt.get("classification_exact_tiles") == expected["tiles"]
            and receipt.get("source_index_exact_tiles") == expected["tiles"]
            and type(receipt.get("checked_pixels")) is int
            and receipt["checked_pixels"] == expected["pixels"]
            and type(links) is int and links == len(expected["links"])
            and isinstance(sources, list) and len(sources) == links
            and all(isinstance(source, dict)
                    and isinstance(source.get("tile_id"), str)
                    and TILE_ID.fullmatch(source["tile_id"])
                    and isinstance(source.get("scene_id"), str)
                    and type(source.get("source_index")) is int
                    and type(source.get("selected_pixels")) is int
                    and source["selected_pixels"] > 0
                    and isinstance(source.get("reader_window_sha256"), str)
                    and SHA256.fullmatch(source["reader_window_sha256"])
                    for source in sources)
        )
        if valid:
            actual_links = {
                (source["tile_id"], source["scene_id"], source["source_index"],
                 source["selected_pixels"])
                for source in sources
            }
            valid = len(actual_links) == links and actual_links == expected["links"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError, TypeError):
        valid = False
        receipt = None
    if not valid:
        raise ValueError("REPLAY_BATCH_EXISTING_RECEIPT_INVALID")
    return receipt


def _fresh_receipt_is_exact(receipt: object, *, archive_sha256: str,
                            job_id: str, month: str, expected: dict) -> bool:
    """Validate the full evidence contract before a new receipt is published."""
    if not isinstance(receipt, dict):
        return False
    sources = receipt.get("replayed_sources")
    links = receipt.get("scene_tile_links")
    if not (
        receipt.get("status") == "PASS"
        and receipt.get("archive_sha256") == archive_sha256
        and receipt.get("job_id") == job_id
        and receipt.get("month") == month
        and receipt.get("scientific_validation") == "COMPUTED_UNVALIDATED"
        and type(receipt.get("expected_tiles")) is int
        and receipt.get("expected_tiles") == expected["tiles"]
        and type(receipt.get("checked_tiles")) is int
        and receipt.get("checked_tiles") == expected["tiles"]
        and type(receipt.get("classification_exact_tiles")) is int
        and receipt.get("classification_exact_tiles") == expected["tiles"]
        and type(receipt.get("source_index_exact_tiles")) is int
        and receipt.get("source_index_exact_tiles") == expected["tiles"]
        and type(receipt.get("checked_pixels")) is int
        and receipt["checked_pixels"] == expected["pixels"]
        and type(links) is int and links == len(expected["links"])
        and isinstance(sources, list) and len(sources) == links
    ):
        return False
    actual_links = set()
    for source in sources:
        if not (
            isinstance(source, dict)
            and isinstance(source.get("tile_id"), str)
            and TILE_ID.fullmatch(source["tile_id"])
            and isinstance(source.get("scene_id"), str)
            and source["scene_id"]
            and type(source.get("source_index")) is int
            and source["source_index"] > 0
            and type(source.get("selected_pixels")) is int
            and source["selected_pixels"] > 0
            and isinstance(source.get("reader_window_sha256"), str)
            and SHA256.fullmatch(source["reader_window_sha256"])
        ):
            return False
        actual_links.add((source["tile_id"], source["scene_id"],
                          source["source_index"], source["selected_pixels"]))
    return len(actual_links) == links and actual_links == expected["links"]


def _completed_receipts(output_dir: Path, expected: dict, archive_sha256: str) -> dict:
    """Index existing receipts by their verified content, not by filename convention."""
    if not Path(output_dir).is_dir():
        return {}
    canonical_names = {
        f"{job_id}-{month}-full-month-source-replay.json": (job_id, month)
        for job_id, month in expected
    }
    completed = {}
    for path in Path(output_dir).glob("*-full-month-source-replay.json"):
        if path.is_symlink():
            if path.name in canonical_names:
                raise ValueError("REPLAY_BATCH_EXISTING_RECEIPT_INVALID")
            continue
        try:
            receipt = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            if path.name in canonical_names:
                raise ValueError("REPLAY_BATCH_EXISTING_RECEIPT_INVALID")
            continue
        key = (receipt.get("job_id"), receipt.get("month")) if isinstance(receipt, dict) else None
        if key not in expected:
            continue
        if key in completed:
            raise ValueError("REPLAY_BATCH_DUPLICATE_EXISTING_RECEIPT")
        job_id, month = key
        completed[key] = _existing_receipt(
            path, archive_sha256=archive_sha256, job_id=job_id, month=month,
            expected=expected[key],
        )
    return completed


def _inventory(archive_path: Path, job_ids: list[str], output_dir: Path,
               max_months: int, max_tiles: int) -> tuple[dict, str, dict]:
    _validate_args(archive_path, job_ids, output_dir, max_months, max_tiles)
    archive_sha256 = _archive_sha256(archive_path)
    work = []
    completed = []
    expected = {}
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for job_id in job_ids:
                plan, _ = _verified_json(archive, f"{PREFIX}{job_id}/plan.json")
                months = plan.get("months")
                tiles = (plan.get("grid") or {}).get("tiles")
                if (not isinstance(months, list) or not months
                        or any(not isinstance(month, str) or not MONTH.fullmatch(month)
                               for month in months)
                        or len(months) != len(set(months))
                        or not isinstance(tiles, list) or not tiles):
                    raise ValueError("REPLAY_BATCH_ARCHIVE_PLAN_INVALID")
                tile_ids = [row.get("tile_id") if isinstance(row, dict) else None for row in tiles]
                if (any(not isinstance(tile_id, str) or not TILE_ID.fullmatch(tile_id)
                        for tile_id in tile_ids)
                        or len(tile_ids) != len(set(tile_ids))):
                    raise ValueError("REPLAY_BATCH_ARCHIVE_PLAN_INVALID")
                if len(tile_ids) > max_tiles:
                    raise ValueError("REPLAY_BATCH_TILE_BUDGET_EXCEEDED")
                for month in months:
                    key = (job_id, month)
                    pixels = 0
                    links = set()
                    month_prefix = f"{PREFIX}{job_id}/months/{month}/"
                    for tile in tiles:
                        width, height = tile.get("width"), tile.get("height")
                        if (type(width) is not int or width <= 0
                                or type(height) is not int or height <= 0):
                            raise ValueError("REPLAY_BATCH_ARCHIVE_PLAN_INVALID")
                        pixels += width * height
                        tile_id = tile["tile_id"]
                        metadata, _ = _verified_json(archive, month_prefix + tile_id + ".json")
                        summary = metadata.get("summary") or {}
                        sources = summary.get("sources")
                        if summary.get("tile_id") != tile_id or not isinstance(sources, list):
                            raise ValueError("REPLAY_BATCH_ARCHIVE_TILE_METADATA_INVALID")
                        for source in sources:
                            scene_id = source.get("scene_id") if isinstance(source, dict) else None
                            source_index = source.get("source_index") if isinstance(source, dict) else None
                            selected = source.get("selected_pixels") if isinstance(source, dict) else None
                            if (not isinstance(scene_id, str) or not scene_id
                                    or type(source_index) is not int or source_index <= 0
                                    or type(selected) is not int or selected <= 0):
                                raise ValueError("REPLAY_BATCH_ARCHIVE_TILE_METADATA_INVALID")
                            link = (tile_id, scene_id, source_index, selected)
                            if link in links:
                                raise ValueError("REPLAY_BATCH_ARCHIVE_TILE_METADATA_INVALID")
                            links.add(link)
                    expected[key] = {"tiles": len(tile_ids), "pixels": pixels, "links": links}
        receipts = _completed_receipts(Path(output_dir), expected, archive_sha256)
        for (job_id, month), tile_count in expected.items():
            row = {"job_id": job_id, "month": month, "tiles": tile_count["tiles"]}
            receipt = receipts.get((job_id, month))
            if receipt is not None:
                completed.append({**row, "scene_tile_links": receipt["scene_tile_links"]})
            else:
                work.append(row)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("REPLAY_BATCH_ARCHIVE_INVALID") from exc
    work.sort(key=lambda row: (row["month"], row["job_id"]))
    completed.sort(key=lambda row: (row["month"], row["job_id"]))
    selected = work[:max_months]
    return ({
        "status": "PLANNED",
        "archive_sha256": archive_sha256,
        "planned_month_count": len(work) + len(completed),
        "completed_month_count": len(completed),
        "pending_month_count": len(work),
        "selected_months": selected,
        "max_tiles_per_month": max_tiles,
    }, archive_sha256, expected)


def plan_replay_batch(archive_path: Path, job_ids: list[str], output_dir: Path, *,
                      max_months: int = 1, max_tiles: int = 200) -> dict:
    """Inspect the immutable archive and verified receipts; perform no source reads."""
    plan, _, _ = _inventory(archive_path, job_ids, output_dir, max_months, max_tiles)
    return plan


def run_replay_batch(archive_path: Path, job_ids: list[str], output_dir: Path, *,
                     max_months: int = 1, max_tiles: int = 200,
                     replay_month=None, source_probe=None, workers: int = 1) -> dict:
    """Replay oldest pending months and persist one immutable receipt per month."""
    if type(workers) is not int or not 1 <= workers <= 4:
        raise ValueError("REPLAY_BATCH_WORKER_COUNT_INVALID")
    plan, archive_sha256, expected_by_month = _inventory(
        archive_path, job_ids, output_dir, max_months, max_tiles,
    )
    preflight = None
    if plan["selected_months"]:
        first = plan["selected_months"][0]
        preflight = _preflight_archive_sources(
            Path(archive_path), first["job_id"], first["month"], source_probe=source_probe,
        )
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    execute = replay_month or replay_archived_month
    completed = []
    for item in plan["selected_months"]:
        replay_kwargs = {"max_tiles": max_tiles}
        if replay_month is None:
            replay_kwargs["workers"] = workers
        receipt = execute(
            Path(archive_path), item["job_id"], item["month"], **replay_kwargs,
        )
        expected = expected_by_month[(item["job_id"], item["month"])]
        if not _fresh_receipt_is_exact(
            receipt, archive_sha256=archive_sha256, job_id=item["job_id"],
            month=item["month"], expected=expected,
        ):
            raise ValueError("REPLAY_BATCH_MONTH_REPLAY_INCOMPLETE")
        path = output_dir / (
            f"{item['job_id']}-{item['month']}-full-month-source-replay.json")
        write_receipt(path, receipt)
        completed.append({**item, "scene_tile_links": receipt["scene_tile_links"]})
    remaining = plan["pending_month_count"] - len(completed)
    return {
        "status": "PASS_COMPLETE" if remaining == 0 else "PASS_WITH_REMAINING_WORK",
        "archive_sha256": archive_sha256,
        "completed_this_run": len(completed),
        "completed_months": completed,
        "remaining_month_count": remaining,
        "max_tiles_per_month": max_tiles,
        "source_preflight": preflight,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--job-id", required=True, action="append",
                        help="job ID from the immutable archive; repeat for multiple series")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--max-months", type=int, default=1,
                        help="upper bound for this invocation (default: 1)")
    parser.add_argument("--max-tiles", type=int, default=200,
                        help="fail closed if any planned month exceeds this tile count")
    parser.add_argument("--workers", type=int, default=1,
                        help="bounded tile readers for live source replay (1-4; default: 1)")
    parser.add_argument("--dry-run", action="store_true",
                        help="show pending work without reading source rasters or writing files")
    args = parser.parse_args(argv)
    try:
        if type(args.workers) is not int or not 1 <= args.workers <= 4:
            raise ValueError("REPLAY_BATCH_WORKER_COUNT_INVALID")
        if args.dry_run:
            result = plan_replay_batch(
                args.archive, args.job_id, args.output_dir,
                max_months=args.max_months, max_tiles=args.max_tiles,
            )
        else:
            result = run_replay_batch(
                args.archive, args.job_id, args.output_dir,
                max_months=args.max_months, max_tiles=args.max_tiles, workers=args.workers,
            )
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc) or type(exc).__name__}, sort_keys=True))
        return 1
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
