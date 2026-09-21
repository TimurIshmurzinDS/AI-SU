"""Import Kazakhstan rivers, lakes and reservoirs from the GeoNames data dump."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalAssertion, CanonicalRelation
from src.core.enums import SourceOrigin
from src.ingestion.service import IngestionService
from src.semantics.ids import relation_id
from src.semantics.store import SemanticStore
from src.storage.catalog import AssetCatalog


SOURCE_NAME = "geonames-kazakhstan-hydro"
SOURCE_URL = "https://download.geonames.org/export/dump/KZ.zip"
COUNTRY_NAME = "Kazakhstan"
ASSERTION_NAMESPACE = uuid.UUID("e4966f7f-7381-4e57-b014-6048a570fe89")


def _kind(feature_code: str) -> str | None:
    code = feature_code.upper()
    if code.startswith("RSV"):
        return "reservoir"
    if code.startswith("LK"):
        return "lake"
    if code.startswith("STM"):
        return "river"
    return None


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
    raw_path = snapshot or (raw_root / stamp / f"KZ_{digest[:12]}.zip")
    if apply and snapshot is None:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_bytes(body)

    source_asset = next(
        (
            item
            for item in AssetCatalog().find_by_source(SOURCE_NAME)
            if item.sha256 == digest
        ),
        None,
    )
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
    store = SemanticStore()
    relations = {item.relation_id: item for item in store.load_relations()}
    assertions = {item.assertion_id: item for item in store.load_assertions()}
    country, _ = registry.get_or_create(
        raw_name=COUNTRY_NAME,
        entity_type="country",
        region=None,
        asset_id=f"source:{SOURCE_NAME}:country",
        source_name=SOURCE_NAME,
        evidence_ids=[],
        metadata_updates={"iso_code": "KZ", "source_backed": True},
    )
    counts = {"river": 0, "lake": 0, "reservoir": 0}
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
                entity, _ = registry.get_or_create(
                    raw_name=name,
                    entity_type=entity_type,
                    region=COUNTRY_NAME,
                    asset_id=f"geonames:{geoname_id}",
                    source_name=SOURCE_NAME,
                    evidence_ids=[],
                    metadata_updates={
                        "latitude": latitude,
                        "longitude": longitude,
                        "coordinate_crs": "EPSG:4326",
                        "location_accuracy": "geonames_point",
                        "country": COUNTRY_NAME,
                        "geonames_id": geoname_id,
                        "feature_code": feature_code,
                        "source_url": source_url,
                        "source_snapshot_sha256": digest,
                        "source_backed": True,
                    },
                    aliases=incoming_aliases,
                    rebuild_lookup=False,
                )
                for alias in incoming_aliases:
                    alias = alias.strip()
                    if alias and alias != entity.canonical_name and alias not in entity.aliases:
                        entity.aliases.append(alias)
                rid = relation_id(
                    subject_entity_id=entity.entity_id,
                    predicate="LOCATED_IN",
                    object_entity_id=country.entity_id,
                )
                relations[rid] = CanonicalRelation(
                    relation_id=rid,
                    subject_entity_id=entity.entity_id,
                    predicate="LOCATED_IN",
                    object_entity_id=country.entity_id,
                    status="ACTIVE",
                    metadata={"source_name": SOURCE_NAME, "country_code": "KZ"},
                )
                aid = "assert_" + uuid.uuid5(ASSERTION_NAMESPACE, rid + "|" + geoname_id).hex
                assertions[aid] = CanonicalAssertion(
                    assertion_id=aid,
                    relation_id=rid,
                    asset_id=f"geonames:{geoname_id}",
                    source_name=SOURCE_NAME,
                    evidence_ids=[],
                    confidence=1.0,
                    extraction_method="geonames_country_dump",
                    source_text=f"GeoNames KZ feature {feature_code}: {name}",
                    metadata={"source_url": source_url, "snapshot_sha256": digest},
                )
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
    }
    if apply:
        registry._rebuild_lookup()
        registry.save()
        store.save(
            relations=list(relations.values()),
            assertions=list(assertions.values()),
            stats={"operation": "geonames_kazakhstan_hydro_import", **result},
        )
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
