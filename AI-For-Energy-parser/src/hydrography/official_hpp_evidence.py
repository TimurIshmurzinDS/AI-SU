"""Bounded official evidence updates for basin hydropower facilities."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.canonical.entity_registry import EntityRegistry
from src.core.enums import SourceOrigin
from src.ingestion.service import IngestionService


SOURCE_NAME = "gov-kz-hpp-evidence"
KORA_HPP_2_URL = (
    "https://www.gov.kz/memleket/entities/zhetysu-natural/press/"
    "article/details/176820"
)
KORA_HPP_2_NAMES = {
    "коринская гэс-2",
    "korinskaya hpp-2",
    "kora hpp-2",
}
# The official notice identifies this as the power-station building/end of the
# HPP-2 site, distinct from the intake structure at the start of the site.
KORA_HPP_2_LATITUDE = 44 + 53 / 60 + 42.02 / 3600
KORA_HPP_2_LONGITUDE = 78 + 49 / 60 + 7.59 / 3600


def _key(value: str) -> str:
    return " ".join(str(value or "").casefold().split())


def apply_official_hpp_evidence(*, apply: bool) -> dict:
    response = httpx.get(KORA_HPP_2_URL, timeout=60.0, follow_redirects=True)
    response.raise_for_status()
    body = response.content
    digest = hashlib.sha256(body).hexdigest()
    asset = None
    if apply:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        raw_path = Path("storage/raw/official_hpp_evidence") / stamp / f"kora_hpp_2_{digest[:12]}.html"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(body)
        asset = IngestionService().ingest_local_file(
            raw_path,
            source_origin=SourceOrigin.AUTO_DOWNLOAD,
            source_name=SOURCE_NAME,
            source_url=KORA_HPP_2_URL,
            extra_metadata={
                "discovery_metadata": {
                    "dataset_role": "official_hpp_coordinate_evidence",
                    "facility": "Коринская ГЭС-2",
                }
            },
        )

    registry = EntityRegistry()
    matches = []
    for entity in registry.entities.values():
        if entity.entity_type != "hydropower_plant":
            continue
        names = {_key(entity.canonical_name), *(_key(alias) for alias in entity.aliases)}
        if names & KORA_HPP_2_NAMES:
            matches.append(entity)
    if len(matches) != 1:
        raise RuntimeError(f"Expected one Korinskaya HPP-2 entity, found {len(matches)}")

    entity = matches[0]
    result = {
        "apply": apply,
        "entity_id": entity.entity_id,
        "canonical_name": entity.canonical_name,
        "latitude": KORA_HPP_2_LATITUDE,
        "longitude": KORA_HPP_2_LONGITUDE,
        "coordinate_role": "power_station_building",
        "source_url": KORA_HPP_2_URL,
        "source_sha256": digest,
        "asset_id": asset.asset_id if asset else None,
    }
    if apply:
        metadata = entity.metadata or {}
        variants = list(metadata.get("coordinate_variants") or [])
        evidence = {
            "latitude": KORA_HPP_2_LATITUDE,
            "longitude": KORA_HPP_2_LONGITUDE,
            "coordinate_crs": "EPSG:4326",
            "coordinate_role": "power_station_building",
            "source_url": KORA_HPP_2_URL,
            "source_asset_id": asset.asset_id,
            "source_sha256": digest,
        }
        if evidence not in variants:
            variants.append(evidence)
        metadata.update({
            "latitude": KORA_HPP_2_LATITUDE,
            "longitude": KORA_HPP_2_LONGITUDE,
            "coordinate_crs": "EPSG:4326",
            "coordinate_mode": "official_dms_converted",
            "location_accuracy": "source_coordinate_power_station_building",
            "coordinate_variants": variants,
        })
        entity.metadata = metadata
        registry._add_source_ref(
            entity,
            asset_id=asset.asset_id,
            source_name=SOURCE_NAME,
            raw_name="Коринская ГЭС-2",
            evidence_ids=[],
        )
        registry.save()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(apply_official_hpp_evidence(apply=args.apply), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
