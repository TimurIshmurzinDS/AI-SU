"""Import Kazakhstan rivers, lakes and reservoirs from the GeoNames data dump."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.canonical.entity_registry import EntityRegistry
from src.core.enums import SourceOrigin
from src.ingestion.service import IngestionService
from src.scope.basin_geometry import point_in_ile_balkhash_basin
from src.storage.catalog import AssetCatalog


SOURCE_NAME = "geonames-kazakhstan-hydro"
SOURCE_URL = "https://download.geonames.org/export/dump/KZ.zip"
REFERENCE_SUBSET = Path("storage/bronze/reference/geonames_ile_balkhash.jsonl")


def _kind(feature_code: str) -> str | None:
    code = feature_code.upper()
    if code.startswith("RSV"):
        return "reservoir"
    if code.startswith("LK"):
        return "lake"
    if code.startswith("STM"):
        return "river"
    return None


def _name_key(value: str) -> str:
    return " ".join(str(value or "").casefold().split())


def _is_geonames_only(entity) -> bool:
    refs = list(entity.source_refs or [])
    return bool(refs) and all(ref.source_name == SOURCE_NAME for ref in refs)


def _application_name_index(registry: EntityRegistry) -> dict[tuple[str, str], set[str]]:
    index: dict[tuple[str, str], set[str]] = {}
    for entity in registry.entities.values():
        if _is_geonames_only(entity):
            continue
        for name in {entity.canonical_name, *(entity.aliases or [])}:
            key = (entity.entity_type, _name_key(name))
            index.setdefault(key, set()).add(entity.entity_id)
    return index


def harvest(
    *,
    apply: bool,
    snapshot: Path | None = None,
    raw_root: Path = Path("storage/raw/geonames_hydro"),
) -> dict:
    if snapshot is not None:
        body = snapshot.read_bytes()
    else:
        response = httpx.get(SOURCE_URL, timeout=120.0, follow_redirects=True)
        response.raise_for_status()
        body = response.content
    digest = hashlib.sha256(body).hexdigest()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    source_asset = next(
        (
            item
            for item in AssetCatalog().find_by_source(SOURCE_NAME)
            if item.sha256 == digest
        ),
        None,
    )
    raw_path = snapshot or (
        Path(source_asset.stored_path)
        if source_asset is not None and source_asset.stored_path
        else raw_root / stamp / f"KZ_{digest[:12]}.zip"
    )
    if apply and snapshot is None and source_asset is None:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(body)
    if apply and source_asset is None:
        source_asset = IngestionService().ingest_local_file(
            raw_path,
            source_origin=SourceOrigin.AUTO_DOWNLOAD,
            source_name=SOURCE_NAME,
            source_url=SOURCE_URL,
            extra_metadata={
                "discovery_metadata": {
                    "dataset_version": datetime.now(timezone.utc).date().isoformat(),
                    "dataset_role": "hydro_object_identity_reference",
                    "country_code": "KZ",
                }
            },
        )

    registry = EntityRegistry()
    application_names = _application_name_index(registry)
    counts = {"river": 0, "lake": 0, "reservoir": 0}
    excluded_outside_basin = 0
    scope_reconciled = 0
    canonical_matches = 0
    ambiguous_matches = 0
    reference_rows: list[dict] = []

    # Reconcile objects imported by older country-wide runs without deleting
    # their source history or provenance.
    for existing in registry.entities.values():
        if not any(ref.source_name == SOURCE_NAME for ref in existing.source_refs):
            continue
        metadata = existing.metadata or {}
        try:
            in_scope = point_in_ile_balkhash_basin(
                float(metadata["latitude"]),
                float(metadata["longitude"]),
            )
        except (KeyError, TypeError, ValueError):
            in_scope = False
        if _is_geonames_only(existing):
            metadata["scope"] = "ili-balkhash-basin-reference"
            metadata["scope_method"] = "point_in_local_basin_polygon"
            metadata["scope_status"] = "REFERENCE_IN_SCOPE" if in_scope else "OUT_OF_SCOPE"
            metadata["reference_layer_only"] = True
            metadata["human_graph_hidden"] = True
        existing.metadata = metadata
        scope_reconciled += 1
    seen: set[tuple[str, str]] = set()

    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        member = next(name for name in archive.namelist() if name.upper() == "KZ.TXT")
        with archive.open(member) as source:
            for raw_line in io.TextIOWrapper(source, encoding="utf-8"):
                columns = raw_line.rstrip("\n").split("\t")
                if len(columns) < 19:
                    continue
                geoname_id, name, ascii_name, aliases, lat_text, lon_text = columns[:6]
                feature_class, feature_code, country_code = columns[6:9]
                entity_type = _kind(feature_code) if feature_class == "H" else None
                if not entity_type or country_code != "KZ" or not name.strip():
                    continue
                try:
                    latitude, longitude = float(lat_text), float(lon_text)
                except ValueError:
                    continue
                if not point_in_ile_balkhash_basin(latitude, longitude):
                    excluded_outside_basin += 1
                    continue
                key = (entity_type, " ".join(name.casefold().split()))
                if key in seen:
                    continue
                seen.add(key)
                source_url = f"https://www.geonames.org/{geoname_id}"
                incoming_aliases = [
                    alias.strip()
                    for alias in [ascii_name, *aliases.split(",")]
                    if alias.strip()
                ]
                reference_rows.append({
                    "geonames_id": geoname_id,
                    "name": name,
                    "ascii_name": ascii_name,
                    "aliases": incoming_aliases,
                    "latitude": latitude,
                    "longitude": longitude,
                    "feature_code": feature_code,
                    "entity_type": entity_type,
                    "source_url": source_url,
                    "source_snapshot_sha256": digest,
                    "scope": "ile-balkhash-basin",
                    "layer_role": "REFERENCE_SPATIAL_LAYER",
                })

                match_ids: set[str] = set()
                for candidate in [name, ascii_name, *incoming_aliases]:
                    match_ids.update(application_names.get(
                        (entity_type, _name_key(candidate)), set()
                    ))
                if len(match_ids) == 1:
                    entity = registry.entities[next(iter(match_ids))]
                    metadata = entity.metadata or {}
                    references = list(metadata.get("geonames_references") or [])
                    if not any(item.get("geonames_id") == geoname_id for item in references):
                        references.append({
                            "geonames_id": geoname_id,
                            "latitude": latitude,
                            "longitude": longitude,
                            "feature_code": feature_code,
                            "source_url": source_url,
                        })
                    metadata["geonames_references"] = references
                    metadata.setdefault("latitude", latitude)
                    metadata.setdefault("longitude", longitude)
                    metadata.setdefault("coordinate_crs", "EPSG:4326")
                    metadata.setdefault("location_accuracy", "geonames_point_reference")
                    entity.metadata = metadata
                    registry._add_source_ref(
                        entity,
                        asset_id=f"geonames:{geoname_id}",
                        source_name=SOURCE_NAME,
                        raw_name=name,
                        evidence_ids=[],
                    )
                    for alias in incoming_aliases:
                        if alias and alias != entity.canonical_name and alias not in entity.aliases:
                            entity.aliases.append(alias)
                    canonical_matches += 1
                elif len(match_ids) > 1:
                    ambiguous_matches += 1
                counts[entity_type] += 1

    result = {
        "apply": apply,
        "source": SOURCE_NAME,
        "source_url": SOURCE_URL,
        "snapshot": str(raw_path),
        "snapshot_sha256": digest,
        "asset_id": source_asset.asset_id if source_asset else None,
        "counts": counts,
        "objects": sum(counts.values()),
        "excluded_outside_basin": excluded_outside_basin,
        "scope_reconciled": scope_reconciled,
        "canonical_matches": canonical_matches,
        "ambiguous_matches": ambiguous_matches,
        "reference_subset": str(REFERENCE_SUBSET),
    }
    if apply:
        REFERENCE_SUBSET.parent.mkdir(parents=True, exist_ok=True)
        REFERENCE_SUBSET.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in reference_rows),
            encoding="utf-8",
        )
        registry._rebuild_lookup()
        registry.save()
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--snapshot", type=Path)
    args = parser.parse_args()
    print(json.dumps(harvest(apply=args.apply, snapshot=args.snapshot), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
