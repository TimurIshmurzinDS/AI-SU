"""Bounded four-season JRC agreement campaign; never a ground-truth claim."""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.request import Request, urlopen

import rasterio

from backend.eo.agreement_metrics import agreement_metrics
from scripts.compare_jrc_open_water import compare_month, sha256

MONTHS = ("2024-02", "2024-05", "2024-08", "2024-11")
TILES = ("70E_50N", "80E_50N")
OFFICIAL_ROOT = "https://s3.waw4-1.cloudferro.com/swift/v1/global-surface-water/download2024/monthlyhistory/VER1-5"


@dataclass
class DownloadBudget:
    total_limit: int = 512_000_000
    file_limit: int = 64_000_000
    used: int = 0

    def check_file(self, size):
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= self.file_limit:
            raise ValueError("REFERENCE_FILE_SIZE_LIMIT")
        if self.used + size > self.total_limit:
            raise ValueError("REFERENCE_DOWNLOAD_BUDGET")

    def consume(self, size):
        if size < 0 or self.used + size > self.total_limit:
            raise ValueError("REFERENCE_DOWNLOAD_BUDGET")
        self.used += size


def download_bounded(stream, target: Path, *, expected_size: int, budget: DownloadBudget):
    budget.check_file(expected_size)
    temporary = target.with_suffix(target.suffix + ".partial")
    count = 0
    if target.exists() or temporary.exists():
        raise FileExistsError(target)
    try:
        with temporary.open("xb") as output:
            while block := stream.read(65536):
                budget.consume(len(block))
                count += len(block)
                if count > expected_size:
                    raise ValueError("REFERENCE_STREAM_TOO_LARGE")
                output.write(block)
        if count != expected_size:
            raise ValueError("REFERENCE_STREAM_TRUNCATED")
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def validate_reference(manifest: Path, month: str) -> dict:
    manifest = manifest.resolve(strict=True)
    reference = json.loads(manifest.read_text(encoding="utf-8"))
    if reference.get("schema") != "jrc-monthly-reference/v1" or reference.get("month") != month:
        raise ValueError("REFERENCE_MONTH_OR_SCHEMA_MISMATCH")
    if not reference.get("files"):
        raise ValueError("REFERENCE_FILES_MISSING")
    seen = set()
    for item in reference["files"]:
        relative = Path(item["relative_path"])
        path = (manifest.parent / relative).resolve(strict=True)
        if (relative.is_absolute() or ".." in relative.parts or path in seen
                or not path.is_relative_to(manifest.parent)):
            raise ValueError("REFERENCE_PATH_INVALID")
        seen.add(path)
        if (path.stat().st_size != item["bytes"] or item["bytes"] > 64_000_000
                or sha256(path) != item["sha256"]):
            raise ValueError("REFERENCE_INTEGRITY_MISMATCH")
    return reference


def acquire_reference(folder: Path, month: str, budget: DownloadBudget) -> Path:
    if month not in MONTHS:
        raise ValueError("CAMPAIGN_MONTH_UNSUPPORTED")
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "manifest.json"
    if manifest.exists():
        validate_reference(manifest, month)
        return manifest
    files = []
    for tile in TILES:
        name = f"monthlyhistory_{tile}_v1_5_{month.replace('-', '_')}.tif"
        url = f"{OFFICIAL_ROOT}/2024/{month.replace('-', '_')}/{name}"
        target = folder / name
        if target.exists():
            # An unmanifested file cannot be trusted or silently overwritten.
            raise ValueError("REFERENCE_UNMANIFESTED_FILE")
        with urlopen(Request(url, method="HEAD"), timeout=45) as response:
            size = int(response.headers["Content-Length"])
            etag = response.headers.get("ETag")
        budget.check_file(size)
        with urlopen(url, timeout=45) as response:
            download_bounded(response, target, expected_size=size, budget=budget)
        with rasterio.open(target) as raster:
            if raster.count != 1 or raster.dtypes != ("uint8",) or str(raster.crs) != "EPSG:4326":
                raise ValueError("REFERENCE_RASTER_FORMAT_INVALID")
            metadata = {"crs": str(raster.crs), "width": raster.width, "height": raster.height,
                        "bounds": list(raster.bounds), "transform": list(raster.transform)[:6]}
        files.append({"relative_path": name, "bytes": size, "sha256": sha256(target),
                      "source_url": url, "etag": etag, "raster": metadata})
        print(json.dumps({"acquired": name, "bytes": size, "campaign_bytes": budget.used}), flush=True)
    payload = {"schema": "jrc-monthly-reference/v1", "month": month, "files": files,
               "dataset": "GSW v1.5 Monthly History", "attribution": "Source: EC JRC/Google",
               "acquired_at": datetime.now(timezone.utc).isoformat(),
               "documentation": "https://global-surface-water.appspot.com/download"}
    manifest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return manifest


def evaluate_campaign(archive_root: Path, manifests: dict[str, Path], output: Path | None = None):
    if set(manifests) != set(MONTHS):
        raise ValueError("CAMPAIGN_REQUIRES_ALL_PREREGISTERED_MONTHS")
    for month in MONTHS:
        validate_reference(manifests[month], month)
    rows = []
    for month in MONTHS:
        comparison = compare_month(archive_root, month, manifests[month])
        if output is not None:
            output.mkdir(parents=True, exist_ok=True)
            (output / f"comparison-{month}.json").write_text(
                json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
        for scope in comparison["scopes"]:
            if scope["reference_geographic_coverage"] != "FULL_AOI":
                raise ValueError("REFERENCE_AOI_COVERAGE_INCOMPLETE")
            metrics = agreement_metrics(scope["area_matrix_km2"])
            rows.append({**scope, "metrics": metrics,
                         "comparison_status": ("AVAILABLE" if metrics["joint_valid_area"] > 0
                                               else "NO_JOINT_VALID_DATA"),
                         "reference_manifest_sha256": comparison["reference_manifest_sha256"]})
        print(json.dumps({"compared": month, "scopes": len(comparison["scopes"])}), flush=True)
    result = {"schema": "open-water-agreement-campaign/v1", "months": list(MONTHS),
              "ground_truth": False, "status": "PRODUCT_AGREEMENT_ONLY",
              "comparison_scope": "CLASSIFIED_CANDIDATE_WATER_WITHIN_SEARCH_AOI",
              "generated_at": datetime.now(timezone.utc).isoformat(), "rows": rows,
              "limitations": ["Not independent accuracy; unknown is not dry.",
                  "Search AOI candidate water is not final connected-target lake area.",
                  "2024 seasonal results do not validate 2025–2026 or three-year trends."]}
    if output is not None:
        (output / "campaign.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        columns = ["month", "scope", "comparison_status", "sentinel_quality_state", "joint_valid_fraction",
                   "precision", "recall", "f1", "iou", "water_area_bias", "unknown_union_area"]
        with (output / "campaign.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            for row in rows:
                flat = {**row, **row["metrics"]}
                writer.writerow({key: flat[key] for key in columns})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--reference-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--download", action="store_true", help="Download bounded official references")
    args = parser.parse_args()
    archive = args.archive_root.resolve(strict=True)
    for path in (args.reference_root.resolve(), args.output.resolve()):
        if path.is_relative_to(archive):
            raise ValueError("CAMPAIGN_MUST_NOT_WRITE_IN_INPUT_ARCHIVE")
    budget = DownloadBudget()
    manifests = {}
    for month in MONTHS:
        if month == "2024-05":
            manifests[month] = archive / "references/jrc/2024-05/manifest.json"
        elif args.download:
            manifests[month] = acquire_reference(args.reference_root / month, month, budget)
        else:
            manifests[month] = args.reference_root / month / "manifest.json"
    evaluate_campaign(archive, manifests, args.output)


if __name__ == "__main__":
    main()
