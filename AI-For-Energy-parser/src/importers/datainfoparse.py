from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import uuid
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

from src.canonical.entity_registry import EntityRegistry
from src.canonical.relations import CanonicalAssertion, CanonicalRelation
from src.ingestion.service import IngestionService
from src.storage.catalog import AssetCatalog
from src.semantics.ids import relation_id
from src.semantics.predicates import (
    LOCATED_AT,
    LOCATED_IN,
    LOCATED_ON,
    OPERATED_BY,
    OWNED_BY,
    PART_OF,
)
from src.semantics.store import SemanticStore


IMPORTER_VERSION = "v14.5k"
SOURCE_PREFIX = "datainfoparse"

EXCLUDED_EXACT = {"vg_code.txt"}
EXCLUDED_SUFFIXES = {".pie", ".ttl"}

SOURCE_INPUT_SUFFIXES = {
    ".csv",
    ".geojson",
    ".json",
    ".jsonl",
    ".parquet",
    ".pdf",
    ".xls",
    ".xlsx",
}
SOURCE_INPUT_EXCLUDED = {
    "source_metrics.csv",
}

# DataAugust is 182k+ global rows. We preserve it in Bronze, but do not send the
# full global workbook through generic extraction. The specialized importer below
# streams only Country/area=Kazakhstan.
RAW_ONLY_SPECIALIZED = {"DataAugust.xlsx", "Hydropower.xlsx"}

# This file contains e-Otinish applicant-level personal data. It is still
# preserved in Bronze/extracted storage, but this importer never projects its
# content into CanonicalEntity/GraphDB.
PII_FILES = {"Выгрузка-02.2026.xlsx"}
SENSITIVE_CONTACT_FILES = {"Сводная (БИН, местоположение) (1) (1).xlsx"}

ENERGY_TYPE_TO_ENTITY = {
    "hydropower": "hydropower_plant",
}

# Exact reuse of canonical KEGOC nodes already present in the project.
EXISTING_HPP_NAMES = {
    "Bukhtarma hydroelectric plant": "Бухтарминский ГЭК",
    "Oskemen hydroelectric plant": "Усть-Каменогорская ГЭС",
    "Shulbi hydroelectric plant": "Шульбинская ГЭС",
}

REGION_ALIASES = {
    "almaty": "Almaty Region",
    "almaty region": "Almaty Region",
    "almaty oblast": "Almaty Region",
    "mangistau": "Mangystau Region",
    "mangystau": "Mangystau Region",
    "mangystau region": "Mangystau Region",
    "turkistan": "Turkistan Region",
    "turkistan region": "Turkistan Region",
    "turkestan": "Turkistan Region",
    "turkestan region": "Turkistan Region",
    "jambyl": "Jambyl Region",
    "zhambyl": "Jambyl Region",
    "jambyl region": "Jambyl Region",
    "jambyl oblysy": "Jambyl Region",
    "kostanay": "Kostanay Region",
    "kostanay region": "Kostanay Region",
    "kostanay oblysy": "Kostanay Region",
    "shygys kazakhstan": "East Kazakhstan Region",
    "east kazakhstan": "East Kazakhstan Region",
    "east kazakhstan region": "East Kazakhstan Region",
    "soltustik kazakhstan": "North Kazakhstan",
    "north kazakhstan": "North Kazakhstan",
    "akmola": "Akmola Region",
    "aqmola": "Akmola Region",
    "akmola region": "Akmola Region",
    "aqmola oblysy": "Akmola Region",
    "aktobe": "Aktobe Region",
    "aktobe region": "Aktobe Region",
    "kyzylorda": "Kyzylorda Region",
    "kyzylorda region": "Kyzylorda Region",
    "qyzylorda oblysy": "Kyzylorda Region",
    "abai region": "Abay Region",
    "abay": "Abay Region",
    "abay region": "Abay Region",
    "jetisu region": "Jetisu Region",
    "jetisu oblysy": "Jetisu Region",
    "karaganda": "Karaganda Region",
    "karaganda region": "Karaganda Region",
    "karagandy region": "Karaganda Region",
    "qaraghandy oblysy": "Karaganda Region",
}

ASSERTION_NAMESPACE = uuid.UUID("15994fac-84d2-48d2-b7cb-43f16bf68519")


def clean(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().split())


def as_float(value):
    text = clean(value).replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def as_year(value):
    number = as_float(value)
    if number is None or number < 1800 or number > 2200:
        return None
    return int(number)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def should_skip_archive_member(name: str) -> bool:
    base = Path(name).name
    if base.casefold() in {item.casefold() for item in EXCLUDED_EXACT}:
        return True
    return Path(base).suffix.casefold() in EXCLUDED_SUFFIXES


def safe_extract_bundle(zip_path: Path) -> tuple[Path, list[dict]]:
    digest = sha256(zip_path)
    root = Path("storage") / "imports" / "datainfoparse" / digest[:16]
    files_root = root / "files"
    files_root.mkdir(parents=True, exist_ok=True)
    inventory = []

    with zipfile.ZipFile(zip_path, "r") as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue

            skipped = should_skip_archive_member(info.filename)
            inventory.append(
                {
                    "name": info.filename,
                    "size": info.file_size,
                    "skipped": skipped,
                }
            )
            if skipped:
                continue

            relative = Path(info.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Unsafe archive member: {info.filename}")

            target = files_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists() or target.stat().st_size != info.file_size:
                with archive.open(info, "r") as source:
                    target.write_bytes(source.read())

    (root / "inventory.json").write_text(
        json.dumps(
            {
                "importer_version": IMPORTER_VERSION,
                "zip_sha256": digest,
                "zip_path": str(zip_path.resolve()),
                "inventory": inventory,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return files_root, inventory


def prepare_bundle(input_path: Path) -> tuple[Path, list[dict]]:
    """Create an immutable import snapshot from a ZIP or a source directory.

    Directory mode intentionally considers only direct children.  It is used for
    the parser repository root, where recursive traversal would incorrectly
    re-import generated storage artifacts as independent sources.
    """
    if input_path.is_file():
        if input_path.suffix.casefold() != ".zip":
            raise ValueError(f"DataInfoParse input must be a ZIP or directory: {input_path}")
        return safe_extract_bundle(input_path)
    if not input_path.is_dir():
        raise FileNotFoundError(input_path)

    candidates = sorted(
        (
            path
            for path in input_path.iterdir()
            if path.is_file()
            and path.suffix.casefold() in SOURCE_INPUT_SUFFIXES
            and path.name.casefold() not in {name.casefold() for name in SOURCE_INPUT_EXCLUDED}
        ),
        key=lambda path: path.name.casefold(),
    )
    if not candidates:
        raise FileNotFoundError(f"No supported source files found in: {input_path}")

    identity = hashlib.sha256()
    inventory: list[dict] = []
    for path in candidates:
        checksum = sha256(path)
        identity.update(path.name.encode("utf-8"))
        identity.update(b"\0")
        identity.update(checksum.encode("ascii"))
        inventory.append(
            {
                "name": path.name,
                "size": path.stat().st_size,
                "sha256": checksum,
                "skipped": should_skip_archive_member(path.name),
            }
        )

    digest = identity.hexdigest()
    root = Path("storage") / "imports" / "datainfoparse" / digest[:16]
    files_root = root / "files"
    files_root.mkdir(parents=True, exist_ok=True)
    for path, item in zip(candidates, inventory):
        if item["skipped"]:
            continue
        target = files_root / path.name
        if not target.exists() or sha256(target) != item["sha256"]:
            shutil.copy2(path, target)

    (root / "inventory.json").write_text(
        json.dumps(
            {
                "importer_version": IMPORTER_VERSION,
                "directory_identity_sha256": digest,
                "source_path": str(input_path.resolve()),
                "inventory": inventory,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return files_root, inventory


def read_dataaugust_kazakhstan(
    path: Path,
) -> list[dict]:
    """
    Stream only the strict Kazakhstan hydropower scope from DataAugust.xlsx.

    Uses openpyxl read_only mode. This intentionally replaces the removed
    low-level XLSX XML reader and keeps memory use bounded for the 182k+ row
    workbook.
    """
    from src.scope.hydro_scope import (
        is_target_hydropower_row,
        load_scope_config,
    )

    workbook = load_workbook(
        filename=path,
        read_only=True,
        data_only=True,
    )

    try:
        if "Power facilities" not in workbook.sheetnames:
            raise ValueError(
                'DataAugust.xlsx is missing sheet "Power facilities". '
                f"Available sheets: {workbook.sheetnames}"
            )

        sheet = workbook[
            "Power facilities"
        ]

        rows = sheet.iter_rows(
            values_only=True
        )

        try:
            header_row = next(
                rows
            )
        except StopIteration:
            return []

        headers = [
            clean(value)
            for value in header_row
        ]

        if not any(headers):
            raise ValueError(
                "Power facilities sheet has an empty header row."
            )

        required = {
            "Country/area",
            "Type",
            "Plant / Project name",
            "Subnational unit (state, province)",
        }

        missing = sorted(
            required
            - set(headers)
        )

        if missing:
            raise ValueError(
                "DataAugust.xlsx is missing required columns: "
                + ", ".join(missing)
            )

        output = []
        scope_config = (
            load_scope_config()
        )

        for values in rows:
            if values is None:
                continue

            record = {
                header: clean(
                    values[index]
                    if index < len(values)
                    else None
                )
                for index, header
                in enumerate(headers)
                if header
            }

            if not any(
                record.values()
            ):
                continue

            if not is_target_hydropower_row(
                record,
                config=scope_config,
            ):
                continue

            output.append(
                record
            )

        return output

    finally:
        workbook.close()

def read_hydropower_enrichment(path: Path | None) -> dict[str, dict]:
    if path is None or not path.exists():
        return {}

    output = {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if clean(row.get("Country/Area 1")).casefold() != "kazakhstan":
                continue
            unit_id = clean(row.get("GEM unit ID"))
            if unit_id:
                output[unit_id] = {
                    key: clean(value)
                    for key, value in row.items()
                    if key is not None
                }
    return output


def normalize_region(value: str) -> tuple[str | None, list[str]]:
    value = clean(value)
    if not value:
        return None, []
    canonical = REGION_ALIASES.get(value.casefold(), value)
    aliases = [value] if value != canonical else []
    return canonical, aliases


def split_semicolon(value: str) -> list[str]:
    return [clean(part) for part in str(value or "").split(";") if clean(part)]


def parse_organization(value: str) -> tuple[str, float | None]:
    value = clean(value)
    match = re.search(r"\[\s*([0-9]+(?:\.[0-9]+)?)\s*%\s*\]\s*$", value)
    share = float(match.group(1)) if match else None
    name = re.sub(r"\s*\[[^\]]+\]\s*$", "", value).strip()
    return name, share


def split_organizations(value: str) -> list[tuple[str, float | None]]:
    output = []
    for part in split_semicolon(value):
        name, share = parse_organization(part)
        if name:
            output.append((name, share))
    return output


def first(rows: list[dict], key: str) -> str:
    for row in rows:
        value = clean(row.get(key))
        if value:
            return value
    return ""


def unique(rows: list[dict], key: str) -> list[str]:
    seen = set()
    output = []
    for row in rows:
        value = clean(row.get(key))
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output


def total_capacity(rows: list[dict]) -> float | None:
    values = [as_float(row.get("Capacity (MW)")) for row in rows]
    values = [value for value in values if value is not None]
    return round(sum(values), 6) if values else None


def group_facilities(rows: list[dict]) -> dict[str, list[dict]]:
    output = defaultdict(list)
    for row in rows:
        key = clean(row.get("GEM location ID")) or clean(row.get("Plant / Project name"))
        if key:
            output[key].append(row)
    return dict(output)


def valid_kz_coordinate(latitude, longitude) -> bool:
    lat = as_float(latitude)
    lon = as_float(longitude)
    if lat is None or lon is None:
        return False
    # deliberately broad Kazakhstan envelope: validation, not geocoding
    return 39.5 <= lat <= 56.5 and 45.0 <= lon <= 88.5


def coordinate_profile(rows: list[dict]) -> dict:
    points = []
    for row in rows:
        lat = as_float(row.get("Latitude"))
        lon = as_float(row.get("Longitude"))
        if not valid_kz_coordinate(lat, lon):
            continue
        points.append((lat, lon))

    unique_points = sorted(set(points))

    if len(unique_points) == 1:
        lat, lon = unique_points[0]
        return {
            "latitude": lat,
            "longitude": lon,
            "wkt": f"POINT({lon} {lat})",
            "coordinate_crs": "EPSG:4326",
            "coordinate_mode": "single_source_point",
            "coordinate_variants": [
                {"latitude": lat, "longitude": lon}
            ],
            "map_ready": True,
        }

    if len(unique_points) > 1:
        return {
            "latitude": None,
            "longitude": None,
            "wkt": None,
            "coordinate_crs": "EPSG:4326",
            "coordinate_mode": "multi_point_units",
            "coordinate_variants": [
                {"latitude": lat, "longitude": lon}
                for lat, lon in unique_points
            ],
            "map_ready": False,
        }

    return {
        "latitude": None,
        "longitude": None,
        "wkt": None,
        "coordinate_crs": "EPSG:4326",
        "coordinate_mode": "missing_or_invalid",
        "coordinate_variants": [],
        "map_ready": False,
    }


def find_existing_entity(
    registry: EntityRegistry,
    *,
    entity_type: str,
    names: Iterable[str],
):
    wanted = {clean(name).casefold() for name in names if clean(name)}
    if not wanted:
        return None

    for entity in registry.all():
        if entity.entity_type != entity_type:
            continue
        candidates = {clean(entity.canonical_name).casefold()}
        candidates.update(clean(alias).casefold() for alias in entity.aliases)
        if wanted & candidates:
            return entity
    return None


def add_aliases(entity, values: Iterable[str]) -> None:
    for value in values:
        value = clean(value)
        if (
            value
            and value != entity.canonical_name
            and value not in entity.aliases
        ):
            entity.aliases.append(value)


def assertion_id(
    relation_id_value: str,
    asset_id: str,
    source_name: str,
) -> str:
    # asset_id is intentionally excluded from semantic identity.
    from src.importers.datainfoparse_ids import stable_assertion_id

    return stable_assertion_id(
        relation_id_value,
        source_name,
    )

def upsert_relation(
    *,
    relations: dict[str, CanonicalRelation],
    assertions: dict[str, CanonicalAssertion],
    subject_entity_id: str,
    predicate: str,
    object_entity_id: str,
    asset_id: str,
    source_name: str,
    source_text: str,
    metadata: dict | None = None,
    confidence: float = 1.0,
) -> tuple[bool, bool]:
    rid = relation_id(
        subject_entity_id=subject_entity_id,
        predicate=predicate,
        object_entity_id=object_entity_id,
    )
    relation_created = False

    if rid not in relations:
        relations[rid] = CanonicalRelation(
            relation_id=rid,
            subject_entity_id=subject_entity_id,
            predicate=predicate,
            object_entity_id=object_entity_id,
            status="ACTIVE",
            metadata={
                "semantic_family": "datainfoparse_energy_geography",
                "semantic_origin": "source_tabular_explicit",
                "source_name": source_name,
                **(metadata or {}),
            },
        )
        relation_created = True

    aid = assertion_id(
        rid,
        asset_id,
        source_name,
    )
    assertion_created = aid not in assertions

    # Refresh the single stable assertion so provenance references the latest
    # immutable SourceAsset while repeated imports stay idempotent.
    assertions[aid] = CanonicalAssertion(
        assertion_id=aid,
        relation_id=rid,
        asset_id=asset_id,
        source_name=source_name,
        evidence_ids=[],
        confidence=confidence,
        extraction_method="deterministic_tabular_datainfoparse_v14_5j",
        source_text=(source_text or "")[:4000],
        metadata={
            "projection_source": "datainfoparse_v14_5k",
            **(metadata or {}),
        },
    )

    return relation_created, assertion_created

def source_text(row: dict) -> str:
    keys = (
        "Type",
        "Plant / Project name",
        "Unit / Phase name",
        "River / Watercourse (hydropower only)",
        "Latitude",
        "Longitude",
        "Subnational unit (state, province)",
        "City",
        "Operator(s)",
        "Owner(s)",
        "GEM location ID",
        "GEM unit/phase ID",
    )
    return " | ".join(
        f"{key}: {row.get(key)}"
        for key in keys
        if clean(row.get(key))
    )


def integrate_energy_master(
    *,
    rows: list[dict],
    hydro_enrichment: dict[str, dict],
    dataaugust_asset_id: str,
    apply: bool,
) -> dict:
    groups = group_facilities(rows)
    type_counts = Counter(clean(row.get("Type")) for row in rows)
    hydro_rows = [row for row in rows if clean(row.get("Type")).casefold() == "hydropower"]

    discovery = {
        "kazakhstan_unit_rows": len(rows),
        "facility_locations": len(groups),
        "type_counts": dict(type_counts),
        "coordinate_rows": sum(
            valid_kz_coordinate(row.get("Latitude"), row.get("Longitude"))
            for row in rows
        ),
        "hydropower_rows": len(hydro_rows),
        "hydropower_with_river": sum(
            bool(clean(row.get("River / Watercourse (hydropower only)")))
            for row in hydro_rows
        ),
        "facility_single_point": sum(
            coordinate_profile(group)["coordinate_mode"]
            == "single_source_point"
            for group in groups.values()
        ),
        "facility_multi_point": sum(
            coordinate_profile(group)["coordinate_mode"]
            == "multi_point_units"
            for group in groups.values()
        ),
    }

    if not apply:
        return {**discovery, "mode": "DRY_RUN"}

    registry = EntityRegistry()
    store = SemanticStore()
    relations = {item.relation_id: item for item in store.load_relations()}
    assertions = {item.assertion_id: item for item in store.load_assertions()}
    stats = Counter()

    country, country_created = registry.get_or_create(
        raw_name="Kazakhstan",
        identity_name="Kazakhstan",
        entity_type="country",
        region=None,
        asset_id=dataaugust_asset_id,
        source_name=f"{SOURCE_PREFIX}-gem-energy",
        evidence_ids=[],
        metadata_updates={"semantic_origin": "datainfoparse_dataaugust"},
    )
    stats["countries_created" if country_created else "countries_reused"] += 1
    add_aliases(country, ["Қазақстан", "Казахстан"])

    for gem_location_id, facility_rows in sorted(groups.items()):
        source_type = clean(first(facility_rows, "Type")).casefold()
        entity_type = ENERGY_TYPE_TO_ENTITY.get(source_type)
        if entity_type is None:
            stats["unsupported_energy_types"] += 1
            continue

        english_name = first(facility_rows, "Plant / Project name")
        local_name = first(facility_rows, "Plant / Project name (local)")
        other_name = first(facility_rows, "Plant / Project name (other)")
        mapped_existing_name = EXISTING_HPP_NAMES.get(english_name)

        existing = find_existing_entity(
            registry,
            entity_type=entity_type,
            names=[mapped_existing_name, english_name, local_name, other_name],
        )

        region_raw = first(facility_rows, "Subnational unit (state, province)")
        region_name, region_aliases = normalize_region(region_raw)
        facility_coordinates = coordinate_profile(facility_rows)
        latitude = facility_coordinates["latitude"]
        longitude = facility_coordinates["longitude"]

        statuses = unique(facility_rows, "Status")
        technologies = unique(facility_rows, "Technology")
        fuels = unique(facility_rows, "Fuel (combustion only)")
        canonical_name = (
            existing.canonical_name
            if existing is not None
            else english_name or local_name or other_name or gem_location_id
        )
        registry_region = (
            existing.region
            if existing is not None
            else region_name or "Kazakhstan"
        )

        metadata = {
            "semantic_origin": "datainfoparse_dataaugust",
            "source_name": f"{SOURCE_PREFIX}-gem-energy",
            "source_type": source_type,
            "gem_location_id": gem_location_id,
            "capacity_mw": total_capacity(facility_rows),
            "unit_count": len(facility_rows),
            "status": " | ".join(statuses),
            "technology": " | ".join(technologies),
            "fuel": " | ".join(fuels),
            "latitude": latitude,
            "longitude": longitude,
            "coordinate_crs": facility_coordinates["coordinate_crs"],
            "coordinate_mode": facility_coordinates["coordinate_mode"],
            "coordinate_variants": facility_coordinates["coordinate_variants"],
            "coordinate_validated": bool(
                facility_coordinates["coordinate_variants"]
            ),
            "location_accuracy": first(facility_rows, "Location accuracy"),
            "wkt": facility_coordinates["wkt"],
            "city": first(facility_rows, "City"),
            "local_area": first(facility_rows, "Local area (taluk, county)"),
            "major_area": first(facility_rows, "Major area (prefecture, district)"),
            "subnational_unit_source": region_raw,
            "wiki_url": first(facility_rows, "GEM.Wiki URL"),
            "river_source": first(
                facility_rows, "River / Watercourse (hydropower only)"
            ),
            "owners_source": unique(facility_rows, "Owner(s)"),
            "operators_source": unique(facility_rows, "Operator(s)"),
            "parents_source": unique(facility_rows, "Parent(s)"),
            "source_unit_ids": unique(facility_rows, "GEM unit/phase ID"),
            "map_ready": facility_coordinates["map_ready"],
        }

        facility, created = registry.get_or_create(
            raw_name=english_name or canonical_name,
            identity_name=canonical_name,
            entity_type=entity_type,
            region=registry_region,
            asset_id=dataaugust_asset_id,
            source_name=f"{SOURCE_PREFIX}-gem-energy",
            evidence_ids=[],
            metadata_updates=metadata,
        )
        stats["facilities_created" if created else "facilities_reused"] += 1
        add_aliases(facility, [english_name, local_name, other_name])

        sample_text = source_text(facility_rows[0])

        def relation(subject, predicate, object_, extra=None, asset_id=None, source=None):
            r_created, a_created = upsert_relation(
                relations=relations,
                assertions=assertions,
                subject_entity_id=subject.entity_id,
                predicate=predicate,
                object_entity_id=object_.entity_id,
                asset_id=asset_id or dataaugust_asset_id,
                source_name=source or f"{SOURCE_PREFIX}-gem-energy",
                source_text=sample_text,
                metadata=extra,
            )
            stats["relations_created"] += int(r_created)
            stats["assertions_created"] += int(a_created)

        relation(facility, LOCATED_IN, country, {"gem_location_id": gem_location_id})

        region_entity = None
        if region_name:
            region_entity, region_created = registry.get_or_create(
                raw_name=region_name,
                identity_name=region_name,
                entity_type="region",
                region=None,
                asset_id=dataaugust_asset_id,
                source_name=f"{SOURCE_PREFIX}-gem-energy",
                evidence_ids=[],
                metadata_updates={"semantic_origin": "datainfoparse_dataaugust"},
            )
            stats["regions_created" if region_created else "regions_reused"] += 1
            add_aliases(region_entity, region_aliases)
            relation(
                facility,
                LOCATED_IN,
                region_entity,
                {"source_region": region_raw},
            )
            relation(region_entity, PART_OF, country, {"source_region": region_raw})

        city_name = first(facility_rows, "City")
        if city_name:
            city, city_created = registry.get_or_create(
                raw_name=city_name,
                identity_name=city_name,
                entity_type="settlement",
                region=region_name,
                asset_id=dataaugust_asset_id,
                source_name=f"{SOURCE_PREFIX}-gem-energy",
                evidence_ids=[],
                metadata_updates={"semantic_origin": "datainfoparse_dataaugust"},
            )
            stats["settlements_created" if city_created else "settlements_reused"] += 1
            relation(facility, LOCATED_AT, city)

        river_name = first(facility_rows, "River / Watercourse (hydropower only)")
        if river_name:
            river, river_created = registry.get_or_create(
                raw_name=river_name,
                identity_name=river_name,
                entity_type="river",
                region="Kazakhstan",
                asset_id=dataaugust_asset_id,
                source_name=f"{SOURCE_PREFIX}-gem-energy",
                evidence_ids=[],
                metadata_updates={
                    "semantic_origin": "datainfoparse_dataaugust",
                    "source_watercourse_name": river_name,
                },
            )
            stats["rivers_created" if river_created else "rivers_reused"] += 1
            if river_name.casefold().endswith(" river"):
                add_aliases(river, [river_name[:-6].strip()])
            relation(
                facility,
                LOCATED_ON,
                river,
                {"source_field": "River / Watercourse (hydropower only)"},
            )

        for owner_raw in unique(facility_rows, "Owner(s)"):
            for owner_name, share in split_organizations(owner_raw):
                owner, owner_created = registry.get_or_create(
                    raw_name=owner_name,
                    identity_name=owner_name,
                    entity_type="organization",
                    region=None,
                    asset_id=dataaugust_asset_id,
                    source_name=f"{SOURCE_PREFIX}-gem-energy",
                    evidence_ids=[],
                    metadata_updates={"semantic_origin": "datainfoparse_dataaugust"},
                )
                stats[
                    "organizations_created" if owner_created else "organizations_reused"
                ] += 1
                relation(
                    facility,
                    OWNED_BY,
                    owner,
                    {"share_percent": share, "source_owner": owner_raw},
                )

        for operator_raw in unique(facility_rows, "Operator(s)"):
            for operator_name, _ in split_organizations(operator_raw):
                operator, operator_created = registry.get_or_create(
                    raw_name=operator_name,
                    identity_name=operator_name,
                    entity_type="organization",
                    region=None,
                    asset_id=dataaugust_asset_id,
                    source_name=f"{SOURCE_PREFIX}-gem-energy",
                    evidence_ids=[],
                    metadata_updates={"semantic_origin": "datainfoparse_dataaugust"},
                )
                stats[
                    "organizations_created"
                    if operator_created
                    else "organizations_reused"
                ] += 1
                relation(
                    facility,
                    OPERATED_BY,
                    operator,
                    {"source_operator": operator_raw},
                )

        for row in facility_rows:
            gem_unit_id = clean(row.get("GEM unit/phase ID"))
            unit_name = clean(row.get("Unit / Phase name"))
            if not (gem_unit_id or unit_name):
                continue

            unit_label = facility.canonical_name + " — " + (unit_name or gem_unit_id)
            unit_latitude = as_float(row.get("Latitude"))
            unit_longitude = as_float(row.get("Longitude"))
            unit_coordinate_valid = valid_kz_coordinate(
                unit_latitude,
                unit_longitude,
            )
            if not unit_coordinate_valid:
                unit_latitude = None
                unit_longitude = None

            unit_metadata = {
                "semantic_origin": "datainfoparse_dataaugust",
                "source_name": f"{SOURCE_PREFIX}-gem-energy",
                "source_type": source_type,
                "gem_location_id": gem_location_id,
                "gem_unit_id": gem_unit_id,
                "capacity_mw": as_float(row.get("Capacity (MW)")),
                "status": clean(row.get("Status")),
                "start_year": as_year(row.get("Start year")),
                "retired_year": as_year(row.get("Retired year")),
                "technology": clean(row.get("Technology")),
                "fuel": clean(row.get("Fuel (combustion only)")),
                "wiki_url": clean(row.get("GEM.Wiki URL")),
                "latitude": unit_latitude,
                "longitude": unit_longitude,
                "coordinate_crs": "EPSG:4326",
                "coordinate_mode": (
                    "source_unit_point"
                    if unit_coordinate_valid
                    else "missing_or_invalid"
                ),
                "coordinate_validated": unit_coordinate_valid,
                "location_accuracy": clean(row.get("Location accuracy")),
                "wkt": (
                    f"POINT({unit_longitude} {unit_latitude})"
                    if unit_coordinate_valid
                    else None
                ),
                "map_ready": unit_coordinate_valid,
                # Complete source record stays canonical metadata for future
                # enrichment, but is intentionally not flattened into GraphDB.
                "source_record": dict(row),
            }

            unit, unit_created = registry.get_or_create(
                raw_name=unit_label,
                identity_name=unit_label,
                entity_type="energy_unit",
                region=region_name or "Kazakhstan",
                asset_id=dataaugust_asset_id,
                source_name=f"{SOURCE_PREFIX}-gem-energy",
                evidence_ids=[],
                metadata_updates=unit_metadata,
            )
            stats["units_created" if unit_created else "units_reused"] += 1

            r_created, a_created = upsert_relation(
                relations=relations,
                assertions=assertions,
                subject_entity_id=unit.entity_id,
                predicate=PART_OF,
                object_entity_id=facility.entity_id,
                asset_id=dataaugust_asset_id,
                source_name=f"{SOURCE_PREFIX}-gem-energy",
                source_text=source_text(row),
                metadata={
                    "gem_unit_id": gem_unit_id,
                    "gem_location_id": gem_location_id,
                },
            )
            stats["relations_created"] += int(r_created)
            stats["assertions_created"] += int(a_created)

            hydro = hydro_enrichment.get(gem_unit_id)
            if hydro:
                facility.metadata.update(
                    {
                        "turbines": hydro.get("Turbines"),
                        "complex": hydro.get("Complex"),
                        "date_last_researched": hydro.get("Date Last Researched"),
                    }
                )
                local_owner = clean(hydro.get("Owner Name (local lang/script)"))
                local_operator = clean(hydro.get("Operator Name (local lang/script)"))

                if local_owner:
                    owners = split_organizations(hydro.get("Owner", ""))
                    if owners:
                        owner_entity = find_existing_entity(
                            registry,
                            entity_type="organization",
                            names=[owners[0][0]],
                        )
                        if owner_entity:
                            add_aliases(owner_entity, [local_owner])

                if local_operator:
                    operators = split_organizations(hydro.get("Operator", ""))
                    if operators:
                        operator_entity = find_existing_entity(
                            registry,
                            entity_type="organization",
                            names=[operators[0][0]],
                        )
                        if operator_entity:
                            add_aliases(operator_entity, [local_operator])

    registry.save()
    store.save(
        relations=list(relations.values()),
        assertions=list(assertions.values()),
        stats={
            "importer": IMPORTER_VERSION,
            "source": "datainfoparse",
            **discovery,
            **dict(stats),
        },
    )

    return {
        **discovery,
        **dict(stats),
        "mode": "APPLY",
        "relations_total": len(relations),
        "assertions_total": len(assertions),
        "canonical_entities_total": len(registry.all()),
    }


def ingest_bundle_files(
    *,
    files_root: Path,
    apply: bool,
    ocr_scanned: bool,
) -> tuple[dict[str, str], list[dict]]:
    asset_ids: dict[str, str] = {}
    results = []

    files = sorted(path for path in files_root.rglob("*") if path.is_file())
    if not apply:
        return {}, [{"file": path.name, "status": "WOULD_INGEST"} for path in files]

    service = IngestionService()
    catalog = AssetCatalog()
    assets_by_sha = {}
    asset_scores: dict[str, int] = {}
    for candidate in catalog.iter_assets():
        if not candidate.sha256:
            continue
        local_extracted = Path("storage") / "extracted" / candidate.asset_id / "document.json"
        score = int(local_extracted.exists()) * 2 + int(
            bool(candidate.stored_path) and Path(candidate.stored_path).exists()
        )
        if score >= asset_scores.get(candidate.sha256, -1):
            assets_by_sha[candidate.sha256] = candidate
            asset_scores[candidate.sha256] = score

    for path in files:
        source_name = (
            f"{SOURCE_PREFIX}-"
            + re.sub(r"[^a-z0-9]+", "-", path.stem.casefold()).strip("-")[:50]
        )
        metadata = {
            "bundle": "datainfoparse",
            "importer_version": IMPORTER_VERSION,
            "contains_pii": path.name in PII_FILES,
            "human_graph_projection_allowed": path.name not in (PII_FILES | SENSITIVE_CONTACT_FILES),
            "contains_sensitive_contacts": path.name in SENSITIVE_CONTACT_FILES,
        }

        try:
            checksum = sha256(path)
            asset = assets_by_sha.get(checksum)
            reused = asset is not None
            if asset is None:
                asset = service.ingest_local_file(
                    path,
                    source_name=source_name,
                    region_hint=None if path.name == "DataAugust.xlsx" else "Kazakhstan",
                    extra_metadata=metadata,
                )
                assets_by_sha[checksum] = asset
            else:
                previous_filename = asset.original_filename
                asset.input_path = str(path.resolve())
                asset.original_filename = path.name
                asset.metadata.update(metadata)
                if previous_filename != path.name:
                    asset.metadata.setdefault("previous_source_filenames", []).append(previous_filename)
                asset.metadata["current_source_filename"] = path.name
                asset.metadata["current_source_path"] = str(path.resolve())
                asset = service.raw_store.save(asset)
                service.raw_store.write_manifest(asset)
            asset_ids[path.name] = asset.asset_id

            if path.name in RAW_ONLY_SPECIALIZED:
                results.append(
                    {
                        "file": path.name,
                        "asset_id": asset.asset_id,
                        "status": (
                            "RAW_REUSED_SPECIALIZED_IMPORT"
                            if reused
                            else "RAW_SAVED_SPECIALIZED_IMPORT"
                        ),
                        "sha256": checksum,
                    }
                )
                continue

            extracted_path_value = asset.metadata.get("extracted_path")
            extracted_path = Path(extracted_path_value) if extracted_path_value else None
            local_extracted = Path("storage") / "extracted" / asset.asset_id / "document.json"
            if extracted_path is None or not extracted_path.exists():
                extracted_path = local_extracted if local_extracted.exists() else None
                if extracted_path is not None:
                    asset.metadata["extracted_path"] = str(extracted_path.resolve())
                    service.raw_store.write_manifest(asset)
            if reused and extracted_path is not None and extracted_path.exists():
                payload = json.loads(extracted_path.read_text(encoding="utf-8"))
                tables = len(payload.get("tables", []))
                text_blocks = len(payload.get("text_blocks", []))
                record_groups = len(payload.get("record_groups", []))
                spatial_features = len(payload.get("spatial_features", []))
                parser_name = asset.metadata.get("parser_name", "existing")
            else:
                document, inspection, extracted_path = service.parse_asset(asset)
                tables = len(document.tables)
                text_blocks = len(document.text_blocks)
                record_groups = len(document.record_groups)
                spatial_features = len(document.spatial_features)
                parser_name = document.parser_name
            item = {
                "file": path.name,
                "asset_id": asset.asset_id,
                "status": "REUSED_PARSED" if reused else "PARSED",
                "sha256": checksum,
                "parser": parser_name,
                "tables": tables,
                "text_blocks": text_blocks,
                "record_groups": record_groups,
                "spatial_features": spatial_features,
                "extracted_path": str(extracted_path),
                "restricted_graph_projection": path.name in (PII_FILES | SENSITIVE_CONTACT_FILES),
            }

            if (
                ocr_scanned
                and path.suffix.casefold() == ".pdf"
                and text_blocks == 0
                and tables == 0
            ):
                try:
                    from src.ocr.service import OCRService

                    OCRService().process_asset(asset.asset_id)
                    item["ocr_status"] = "DONE"
                except Exception as exc:
                    item["ocr_status"] = "FAILED"
                    item["ocr_error"] = str(exc)

            results.append(item)
        except Exception as exc:
            results.append(
                {
                    "file": path.name,
                    "status": "FAILED",
                    "error": str(exc),
                }
            )

    return asset_ids, results


def run(
    zip_path: str | Path,
    *,
    apply: bool = False,
    ocr_scanned: bool = False,
) -> dict:
    zip_path = Path(zip_path).resolve()
    if not zip_path.exists():
        raise FileNotFoundError(zip_path)

    files_root, inventory = prepare_bundle(zip_path)

    dataaugust = files_root / "DataAugust.xlsx"
    if not dataaugust.exists():
        raise FileNotFoundError("DataAugust.xlsx is required for geospatial import")

    rows = read_dataaugust_kazakhstan(dataaugust)
    hydro_enrichment = read_hydropower_enrichment(files_root / "Dataframe2.csv")

    asset_ids, ingestion = ingest_bundle_files(
        files_root=files_root,
        apply=apply,
        ocr_scanned=ocr_scanned,
    )

    dataaugust_asset_id = asset_ids.get("DataAugust.xlsx") or (
        "dryrun:" + sha256(dataaugust)[:24]
    )

    semantic = integrate_energy_master(
        rows=rows,
        hydro_enrichment=hydro_enrichment,
        dataaugust_asset_id=dataaugust_asset_id,
        apply=apply,
    )

    if apply:
        from src.scope.hydro_topology import (
            enrich_hydro_topology,
        )
        semantic["hydro_topology"] = (
            enrich_hydro_topology()
        )

    dwh = {"status": "SKIPPED_DRY_RUN"}

    if apply:
        from src.dwh.energy_assets import sync_energy_assets
        from src.dwh.source_tabular import sync_source_tabular
        dwh = {
            "status": "SYNCED",
            "source_tabular": sync_source_tabular(files_root, asset_ids),
            **sync_energy_assets(),
        }

    report = {
        "mode": "APPLY" if apply else "DRY_RUN",
        "importer_version": IMPORTER_VERSION,
        "zip": str(zip_path) if zip_path.is_file() else None,
        "input": str(zip_path),
        "excluded": [item["name"] for item in inventory if item["skipped"]],
        "included": [item["name"] for item in inventory if not item["skipped"]],
        "ingestion": ingestion,
        "semantic": semantic,
        "dwh": dwh,
        "privacy": {
            "restricted_source_files": sorted(PII_FILES | SENSITIVE_CONTACT_FILES),
            "pii_source_files": sorted(PII_FILES),
            "sensitive_contact_source_files": sorted(SENSITIVE_CONTACT_FILES),
            "policy": (
                "Applicant-level personal data and registry contact details are "
                "preserved in source storage but are not projected by this importer "
                "into the human semantic graph."
            ),
        },
        "geospatial": {
            "coordinate_model": "WGS84 / EPSG:4326",
            "wkt": "POINT(longitude latitude), derived from source coordinates",
            "river_geometry": (
                "The bundle contains river names/topology, not river polylines. "
                "No river geometry is invented."
            ),
        },
    }

    report_root = Path("storage") / "imports" / "datainfoparse"
    report_root.mkdir(parents=True, exist_ok=True)
    mode_name = "apply" if apply else "dry_run"
    report_id = hashlib.sha256(
        json.dumps(report, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()[:16]
    historical_path = report_root / f"report_{mode_name}_{report_id}.json"
    report["report_path"] = str(historical_path)
    historical_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    report_path = report_root / "latest_report.json"
    report_path.write_text(historical_path.read_text(encoding="utf-8"), encoding="utf-8")
    return report


def print_report(report: dict) -> None:
    semantic = report["semantic"]
    print()
    print("DataInfoParse import:", report["mode"])
    print("included files:", len(report["included"]))
    print("excluded:", report["excluded"])
    print("Kazakhstan unit rows:", semantic.get("kazakhstan_unit_rows"))
    print("facility locations:", semantic.get("facility_locations"))
    print("coordinate rows:", semantic.get("coordinate_rows"))
    print("single-point facilities:", semantic.get("facility_single_point"))
    print("multi-point facilities:", semantic.get("facility_multi_point"))
    print("hydropower rows:", semantic.get("hydropower_rows"))
    print("hydropower with river:", semantic.get("hydropower_with_river"))
    print("types:", semantic.get("type_counts"))

    if report["mode"] == "APPLY":
        print("canonical entities total:", semantic.get("canonical_entities_total"))
        print("relations total:", semantic.get("relations_total"))
        print("assertions total:", semantic.get("assertions_total"))
        print("new facilities:", semantic.get("facilities_created", 0))
        print("reused facilities:", semantic.get("facilities_reused", 0))
        print("rivers created:", semantic.get("rivers_created", 0))

        dwh = report.get("dwh") or {}
        print("DWH status:", dwh.get("status"))
        print("DWH energy facilities:", dwh.get("energy_facilities"))
        print("DWH energy units:", dwh.get("energy_units"))
        print("DWH energy relations:", dwh.get("energy_relations"))
        print("DWH map points:", dwh.get("map_points"))
        print(
            "DWH hydropower with river:",
            dwh.get("hydropower_with_river"),
        )

    print("report: storage/imports/datainfoparse/latest_report.json")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import DataInfoParse sources + Kazakhstan energy geospatial semantics."
    )
    parser.add_argument("zip_path", help="Path to datainfoparse.zip or a source directory")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist Bronze/extracted/canonical/semantic state.",
    )
    parser.add_argument(
        "--ocr-scanned",
        action="store_true",
        help="Run the existing OCR service for scanned PDFs with no native text/tables.",
    )
    args = parser.parse_args()

    report = run(
        args.zip_path,
        apply=args.apply,
        ocr_scanned=args.ocr_scanned,
    )
    print_report(report)


if __name__ == "__main__":
    main()
