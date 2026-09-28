"""Register the exact source documents used by curated HPP relations.

This is deliberately a bounded provenance repair, not a discovery crawler.  It
downloads only the allow-listed documents below, stores their bytes in the
content-addressed Bronze store, and emits a deterministic lookup used by the
research dataset builder.  Re-running the script reuses the SourceAsset whose
source URL and canonical source key already match.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
if str(PARSER_ROOT) not in sys.path:
    sys.path.insert(0, str(PARSER_ROOT))

from src.core.config import settings  # noqa: E402
from src.core.enums import SourceOrigin  # noqa: E402
from src.ingestion.service import IngestionService  # noqa: E402
from src.sources.automatic.downloader import HTTPDownloader  # noqa: E402
from src.storage.catalog import AssetCatalog  # noqa: E402


settings.project_root = PARSER_ROOT
settings.storage_root = PARSER_ROOT / "storage"

OUTPUT = (
    PARSER_ROOT
    / "storage/orchestration/audit/hpp_relation_source_assets.json"
)
SOURCES = {
    "web:ili-balkhash-hydrography-v14.5q:moynak_official": {
        "url": (
            "https://samruk-energy.kz/en/company/group-of-companies/"
            "ao-mojnakskaya-gidroelektrostantsiya-imeni-u-d-kantaeva"
        ),
        "source_name": "Samruk-Energy",
        "description": "Official Moynak HPP company page used by the curated hydrography assertion.",
    },
    "web:ili-balkhash-hydrography-v14.5q:samruk_water_sources": {
        "url": "https://ar2019.samruk-energy.kz/en/ecology_category.php",
        "source_name": "Samruk-Energy",
        "description": "Official annual-report water-sources page used by the curated hydrography assertion.",
    },
}


def existing_assets() -> dict[str, object]:
    result: dict[str, object] = {}
    for asset in AssetCatalog().iter_assets():
        key = str((asset.metadata or {}).get("canonical_source_key") or "")
        expected = SOURCES.get(key)
        if expected and asset.source_url == expected["url"]:
            result[key] = asset
    return result


def register() -> dict[str, object]:
    assets = existing_assets()
    downloader = HTTPDownloader(timeout=90.0)
    service = IngestionService()
    created = 0
    for key, source in SOURCES.items():
        if key in assets:
            continue
        download = downloader.download(str(source["url"]))
        try:
            asset = service.ingest_local_file(
                download.local_path,
                source_origin=SourceOrigin.AUTO_DOWNLOAD,
                source_name=str(source["source_name"]),
                source_url=str(source["url"]),
                region_hint="Ile-Balkhash Basin",
                extra_metadata={
                    "canonical_source_key": key,
                    "source_profile": "hpp-relation-lineage",
                    "resource_kind": "curated_relation_source",
                    "description": source["description"],
                    "http_final_url": download.final_url,
                    "http_status_code": download.status_code,
                    "http_content_type": download.content_type,
                },
            )
            assets[key] = asset
            created += 1
        finally:
            temp_dir = download.local_path.parent.resolve()
            allowed = (settings.temp_dir / "downloads").resolve()
            if allowed in temp_dir.parents:
                shutil.rmtree(temp_dir)

    entries = {}
    for key in sorted(SOURCES):
        asset = assets[key]
        stored_path = Path(str(asset.stored_path)).resolve()
        try:
            portable_path = stored_path.relative_to(PARSER_ROOT.resolve()).as_posix()
        except ValueError:
            portable_path = stored_path.as_posix()
        entries[key] = {
            "asset_id": asset.asset_id,
            "source_name": asset.source_name,
            "source_url": asset.source_url,
            "sha256": asset.sha256,
            "size_bytes": asset.size_bytes,
            "retrieved_at": asset.retrieved_at.isoformat(),
            "publication_date": (
                asset.publication_date.isoformat() if asset.publication_date else None
            ),
            "stored_path": portable_path,
            "ingestion_id": asset.ingestion_id,
            "status": asset.status.value,
        }
    payload = {
        "schema": "ai-energy-hpp-relation-source-assets/v1",
        "purpose": "Resolve canonical assertion source keys to immutable Bronze SourceAssets.",
        "entries": entries,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"created": created, "reused": len(SOURCES) - created, "output": str(OUTPUT), **payload}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.parse_args()
    print(json.dumps(register(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
