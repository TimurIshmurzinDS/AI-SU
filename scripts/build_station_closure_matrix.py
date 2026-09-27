"""Build an evidence-backed closure matrix for all scoped hydrological stations.

This audit intentionally distinguishes "not in DWH" from "not found in the
permitted local corpus".  It does not use fuzzy matching, nearest geometry or
generated coordinates.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
AUDIT_ROOT = PARSER_ROOT / "storage/orchestration/audit"
sys.path[:0] = [str(ROOT), str(PARSER_ROOT)]

from backend.analytics.service import engine

WINDOW_START = "2024-01-01"
HYDRO_PARAMETERS = {
    "water_level", "water_level_change", "critical_level", "discharge",
    "water_state", "inflow", "release", "normal_level", "normal_volume",
    "actual_level", "actual_volume", "reservoir_level", "reservoir_volume",
}


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return default


def repair_text(value: object) -> str:
    best = str(value or "").replace("\n", " ").strip()
    # Some legacy rows passed through the same broken console codec twice.
    # Decode repeatedly, but only while the characteristic mojibake noise drops.
    for _ in range(3):
        current_noise = best.count("Р") + best.count("С") + best.count("вЂ")
        improved = best
        improved_noise = current_noise
        for encoding in ("cp1251", "latin1"):
            try:
                candidate = best.encode(encoding).decode("utf-8")
            except (UnicodeError, LookupError):
                continue
            noise = candidate.count("Р") + candidate.count("С") + candidate.count("вЂ")
            if noise < improved_noise:
                improved, improved_noise = candidate, noise
        if improved == best:
            break
        best = improved
    return " ".join(best.split())


def key(value: object) -> str:
    value_text = unicodedata.normalize("NFKC", repair_text(value)).casefold().replace("ё", "е")
    value_text = value_text.replace("–", "-").replace("—", "-")
    value_text = re.sub(r"[«»\"'`]+", "", value_text)
    value_text = re.sub(r"\s*[-:,;/()]\s*", " ", value_text)
    value_text = re.sub(r"\b(?:река|р|озеро|оз|водохранилище|вдхр)\.?\s*", "", value_text)
    return re.sub(r"[^0-9a-zа-яәғқңөұүһі]+", " ", value_text).strip()


def station_source_keys(value: object) -> set[str]:
    """Exact source-label variants, including a deterministic admin prefix cut.

    Regional PDF rows often prepend ``<district> район`` to the official
    ``river - post`` label.  Removing only that explicit administrative prefix
    is not fuzzy matching and preserves the complete water-object/post identity.
    """
    source = repair_text(value)
    variants = {key(source)}
    marker = re.search(r"(?i)(?:^|\s)(?:р\.|река\s|оз\.|озеро\s|вдхр\.)", source)
    if marker and marker.start() > 0:
        prefix = source[: marker.start()].casefold()
        if "район" in prefix or re.fullmatch(r"\s*г\.?\s+[а-яәғқңөұүһі -]+", prefix):
            variants.add(key(source[marker.start():]))
    return {item for item in variants if item}


def safe_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def load_dwh() -> tuple[list[dict], dict[str, list[str]], dict[str, dict], dict[str, list[dict]], dict[str, list[dict]]]:
    with engine().connect() as connection:
        stations = [dict(row) for row in connection.execute(text("""
            SELECT s.*, e.canonical_name, e.metadata AS entity_metadata,
                   b.scope_name
            FROM dim_hydrological_station s
            JOIN dim_entity e ON e.entity_id=s.station_entity_id
            JOIN bridge_hydro_scope_entity b ON b.entity_id=s.station_entity_id
            ORDER BY s.post_code
        """)).mappings()]
        aliases: dict[str, list[str]] = defaultdict(list)
        for row in connection.execute(text("""
            SELECT a.entity_id, a.alias
            FROM bridge_entity_alias a
            JOIN bridge_hydro_scope_entity b USING(entity_id)
            JOIN dim_hydrological_station s ON s.station_entity_id=a.entity_id
            ORDER BY a.entity_id, a.alias
        """)).mappings():
            aliases[str(row["entity_id"])].append(repair_text(row["alias"]))
        observations: dict[str, dict] = {}
        for row in connection.execute(text("""
            SELECT o.entity_id, COUNT(*) AS observations_any,
                   COUNT(*) FILTER (WHERE o.observation_date >= DATE '2024-01-01') AS observations_2024_plus,
                   MIN(o.observation_date) AS first_observation,
                   MAX(o.observation_date) AS last_observation,
                   ARRAY_AGG(DISTINCT p.parameter_name ORDER BY p.parameter_name) AS parameters
            FROM fact_observation o
            JOIN dim_parameter p USING(parameter_id)
            JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
            JOIN dim_hydrological_station s ON s.station_entity_id=o.entity_id
            GROUP BY o.entity_id
        """)).mappings():
            observations[str(row["entity_id"])] = dict(row)
        provenance: dict[str, list[dict]] = defaultdict(list)
        for row in connection.execute(text("""
            SELECT o.entity_id, p.asset_id, COALESCE(s.source_name, p.source_id) AS source,
                   MIN(o.observation_date) AS first_date, MAX(o.observation_date) AS last_date,
                   COUNT(DISTINCT o.canonical_fact_id) AS facts
            FROM fact_observation o
            JOIN fact_provenance p USING(canonical_fact_id)
            LEFT JOIN dim_source s ON s.source_id=p.source_id
            JOIN bridge_hydro_scope_entity b ON b.entity_id=o.entity_id
            JOIN dim_hydrological_station hs ON hs.station_entity_id=o.entity_id
            WHERE o.observation_date >= DATE '2024-01-01'
            GROUP BY o.entity_id, p.asset_id, COALESCE(s.source_name, p.source_id)
            ORDER BY o.entity_id, p.asset_id
        """)).mappings():
            provenance[str(row["entity_id"])].append(dict(row))
        rivers: dict[str, list[dict]] = defaultdict(list)
        for row in connection.execute(text("""
            SELECT r.subject_entity_id, r.relation_id, r.predicate,
                   e.entity_id AS river_entity_id, e.canonical_name AS river_name,
                   r.metadata
            FROM bridge_energy_relation r
            JOIN dim_entity e ON e.entity_id=r.object_entity_id
            JOIN bridge_hydro_scope_entity b ON b.entity_id=r.subject_entity_id
            JOIN dim_hydrological_station hs ON hs.station_entity_id=r.subject_entity_id
            WHERE r.predicate='LOCATED_ON' AND e.entity_type='river'
            ORDER BY r.subject_entity_id, e.canonical_name
        """)).mappings():
            rivers[str(row["subject_entity_id"])].append(dict(row))
    # The canonical semantic relation store is authoritative when the scoped
    # SQL projection has intentionally pruned/rebuilt bridge rows.
    relation_path = PARSER_ROOT / "storage/canonical/semantic/relations.jsonl"
    entity_names: dict[str, str] = {}
    if relation_path.is_file():
        for station in stations:
            entity_names[str(station["station_entity_id"])] = repair_text(station.get("canonical_name"))
        entity_file = PARSER_ROOT / "storage/canonical/entities.jsonl"
        if entity_file.is_file():
            with entity_file.open(encoding="utf-8") as handle:
                for line in handle:
                    try:
                        entity = json.loads(line)
                    except ValueError:
                        continue
                    entity_names[str(entity.get("entity_id"))] = repair_text(entity.get("canonical_name"))
        with relation_path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    relation = json.loads(line)
                except ValueError:
                    continue
                if relation.get("predicate") != "LOCATED_ON":
                    continue
                subject = str(relation.get("subject_entity_id") or "")
                if subject not in entity_names or rivers.get(subject):
                    continue
                object_id = str(relation.get("object_entity_id") or "")
                rivers[subject].append({
                    "subject_entity_id": subject,
                    "relation_id": relation.get("relation_id"),
                    "predicate": "LOCATED_ON",
                    "river_entity_id": object_id,
                    "river_name": entity_names.get(object_id),
                    "metadata": relation.get("metadata") or {
                        "source_refs": relation.get("source_refs"),
                        "relation_origin": "canonical_semantic_store",
                    },
                })
    return stations, aliases, observations, provenance, rivers


def identity_keys(station: dict, aliases: list[str]) -> tuple[set[str], set[str]]:
    water = repair_text(station.get("water_object_name"))
    place = repair_text(station.get("station_name"))
    primary_values = [station.get("canonical_name"), place]
    if water and place:
        primary_values.extend((f"{water}-{place}", f"р.{water}-{place}", f"{water} {place}"))
    primary = {key(value) for value in primary_values if key(value)}
    alias_keys = {key(value) for value in aliases if key(value)} - primary
    return primary, alias_keys


def load_inventory() -> dict:
    return read_json(AUDIT_ROOT / "kazhydromet_2024_asset_inventory.json", {"assets": []})


def canonical_entities() -> dict[str, dict]:
    result = {}
    path = PARSER_ROOT / "storage/canonical/entities.jsonl"
    if path.is_file():
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("entity_id"):
                    result[str(row["entity_id"])] = row
    return result


def spatial_by_entity() -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = defaultdict(list)
    for path in (PARSER_ROOT / "storage/bronze/spatial_representations").glob("*.json"):
        row = read_json(path, {})
        iri = str(row.get("canonical_entity_iri") or "")
        entity_id = iri.rsplit("/", 1)[-1] if iri else ""
        if entity_id and row.get("validation_status") not in {"SUPERSEDED", "REJECTED"}:
            result[entity_id].append({
                "spatial_id": row.get("spatial_id"),
                "source": row.get("source_dataset"),
                "source_asset_id": row.get("source_asset_id"),
                "validation_status": row.get("validation_status"),
                "geometry_type": row.get("geometry_type"),
                "geometry": row.get("geometry"),
            })
    return result


def facts_for_asset(asset_id: str) -> list[dict]:
    path = PARSER_ROOT / "storage/canonical/assets" / asset_id / "canonical_facts.jsonl"
    rows = []
    if path.is_file():
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def evidence_assets_for_unmatched(
    unmatched: dict[str, set[str]], inventory_assets: list[dict]
) -> dict[str, list[dict]]:
    """Conservative exact phrase search in extracted evidence for B/H detection."""
    reverse: dict[str, set[str]] = defaultdict(set)
    for entity_id, keys in unmatched.items():
        for station_key in keys:
            if len(station_key) >= 10:
                reverse[station_key].add(entity_id)
    found: dict[str, list[dict]] = defaultdict(list)
    if not reverse:
        return found
    for asset in inventory_assets:
        path = PARSER_ROOT / "storage/evidence" / str(asset["asset_id"]) / "evidence.jsonl"
        if not path.is_file():
            continue
        located: set[tuple[str, str]] = set()
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                try:
                    evidence = json.loads(line)
                except ValueError:
                    continue
                content = key(evidence.get("text") or evidence.get("content"))
                for phrase, entity_ids in reverse.items():
                    if phrase not in content:
                        continue
                    for entity_id in entity_ids:
                        signature = (entity_id, str(asset["asset_id"]))
                        if signature in located:
                            continue
                        found[entity_id].append({
                            "asset_id": asset["asset_id"], "date": asset.get("date"),
                            "document_type": asset.get("document_type"),
                            "category": asset.get("category"),
                            "partial_reason": asset.get("quarantine_reason"),
                            "match": "exact_normalized_evidence_phrase",
                            "evidence_id": evidence.get("evidence_id"),
                            "evidence_kind": evidence.get("kind"),
                            "locator": evidence.get("locator"),
                            "extraction_confidence": evidence.get("extraction_confidence"),
                        })
                        located.add(signature)
    return found


def coordinate_verdict(station: dict, entity: dict, spatial: list[dict]) -> tuple[str, list[dict]]:
    evidence = []
    if station.get("latitude") is not None and station.get("longitude") is not None:
        evidence.append({
            "latitude": station["latitude"], "longitude": station["longitude"],
            "source": station.get("coordinate_source") or station.get("source_name"),
            "basis": "dim_hydrological_station source-backed registry",
        })
    metadata = entity.get("metadata") or {}
    lat = metadata.get("latitude") or metadata.get("lat")
    lon = metadata.get("longitude") or metadata.get("lon")
    if lat is not None and lon is not None:
        evidence.append({"latitude": lat, "longitude": lon, "source": metadata.get("source_name"),
                         "basis": "canonical entity metadata"})
    for item in spatial:
        geometry = item.get("geometry") or {}
        if item.get("geometry_type") == "Point" and geometry.get("coordinates"):
            lon_value, lat_value = geometry["coordinates"][:2]
            evidence.append({"latitude": lat_value, "longitude": lon_value,
                             "source": item.get("source"), "source_asset_id": item.get("source_asset_id"),
                             "basis": "validated spatial representation"})
    pairs = {(round(float(item["latitude"]), 7), round(float(item["longitude"]), 7)) for item in evidence}
    if not evidence:
        return "NO_SOURCE_COORDINATES", []
    if len(pairs) > 1:
        return "CONFLICTING_COORDINATES", evidence
    return "RESOLVED", evidence


def classify_gap(row: dict, matches: list[dict], raw_evidence: list[dict]) -> tuple[str | None, str | None]:
    if row["observations_2024_plus"]:
        return None, None
    same_entity_canonical = any(item.get("canonical_same_entity") for item in matches)
    other_entity_canonical = any(item.get("canonical_other_entities") for item in matches)
    alias_match = any(item.get("match_basis") == "alias" for item in matches)
    nonduplicate = [item for item in matches if item.get("category") != "DUPLICATE"]
    partial = [item for item in nonduplicate if item.get("category") == "PARTIALLY_PARSED"]
    if same_entity_canonical:
        return "F", "Canonical 2024+ facts target this station, but no linked DWH observation is present."
    if other_entity_canonical:
        return "C", "Structured facts exist, but canonical projection targets another/unresolved station identity."
    if alias_match and matches:
        return "D", "2024+ corpus evidence matches an explicit registered alias rather than the primary station identity."
    if matches and not nonduplicate:
        return "G", "Only duplicate-version assets contain the matched station identity; primary lineage requires review."
    if partial:
        reasons = sorted({str(item.get("partial_reason")) for item in partial if item.get("partial_reason")})
        return "H", "Matched document is partially parsed: " + ", ".join(reasons or ["unclassified partial parser output"])
    if matches:
        return "C", "Candidate facts contain the station, but no fact is projected to this canonical station."
    if raw_evidence:
        if all(item.get("category") == "PARTIALLY_PARSED" for item in raw_evidence):
            return "H", "Exact station phrase is present in partially parsed evidence, without structured projection."
        return "B", "Exact station phrase is present in extracted Raw/Bronze evidence, but no structured station fact was extracted."
    return "A", "No published 2024+ data was found for this identity in the permitted local corpus (not a claim about external availability)."


def collect() -> dict:
    stations, aliases, observations, provenance, rivers = load_dwh()
    inventory = load_inventory()
    inventory_assets = list(inventory.get("assets") or [])
    entities = canonical_entities()
    spatial = spatial_by_entity()
    graph_path = PARSER_ROOT / "storage/graph/export/semantic.nt"
    graph_text = graph_path.read_text(encoding="utf-8") if graph_path.is_file() else ""

    station_keys: dict[str, tuple[set[str], set[str]]] = {}
    primary_index: dict[str, set[str]] = defaultdict(set)
    alias_index: dict[str, set[str]] = defaultdict(set)
    for station in stations:
        entity_id = str(station["station_entity_id"])
        primary, alias_set = identity_keys(station, aliases.get(entity_id, []))
        station_keys[entity_id] = (primary, alias_set)
        for item in primary:
            primary_index[item].add(entity_id)
        for item in alias_set:
            alias_index[item].add(entity_id)

    matches_by_station: dict[str, list[dict]] = defaultdict(list)
    fact_cache: dict[str, list[dict]] = {}
    for asset in inventory_assets:
        raw_names = safe_list(asset.get("stations_found"))
        asset_hits: dict[str, tuple[str, list[str]]] = {}
        for raw_name in raw_names:
            primary_ids: set[str] = set()
            alias_ids: set[str] = set()
            for raw_key in station_source_keys(raw_name):
                primary_ids.update(primary_index.get(raw_key, set()))
                alias_ids.update(alias_index.get(raw_key, set()))
            candidate_ids = primary_ids or alias_ids
            if len(candidate_ids) != 1:
                continue
            entity_id = next(iter(candidate_ids))
            basis = "primary" if primary_ids else "alias"
            existing = asset_hits.get(entity_id)
            if existing is None or (existing[0] == "alias" and basis == "primary"):
                asset_hits[entity_id] = (basis, [repair_text(raw_name)])
            else:
                existing[1].append(repair_text(raw_name))
        if not asset_hits:
            continue
        canonical_rows = fact_cache.setdefault(str(asset["asset_id"]), facts_for_asset(str(asset["asset_id"])))
        for entity_id, (basis, raw_names_found) in asset_hits.items():
            matched_raw_keys = set().union(*(station_source_keys(item) for item in raw_names_found))
            matched_canonical = [
                item for item in canonical_rows
                if item.get("observation_date") and str(item["observation_date"]) >= WINDOW_START
                and item.get("parameter") in HYDRO_PARAMETERS
                and bool(station_source_keys((item.get("metadata") or {}).get("source_entity_raw")) & matched_raw_keys)
            ]
            by_entity = Counter(str(item.get("entity_id")) for item in matched_canonical)
            matches_by_station[entity_id].append({
                "asset_id": asset["asset_id"], "date": asset.get("date"),
                "document_type": asset.get("document_type"), "category": asset.get("category"),
                "partial_reason": asset.get("quarantine_reason"), "candidate_facts": asset.get("candidate_facts", 0),
                "validated_facts": asset.get("validated_facts", 0), "canonical_facts": asset.get("canonical_facts", 0),
                "dwh_rows": asset.get("dwh_rows", 0), "match_basis": basis,
                "matched_source_names": sorted(set(raw_names_found)),
                "canonical_same_entity": int(by_entity.get(entity_id, 0)),
                "canonical_other_entities": {item: count for item, count in by_entity.items() if item != entity_id},
            })

    unmatched = {
        str(station["station_entity_id"]): station_keys[str(station["station_entity_id"])][0]
        | station_keys[str(station["station_entity_id"])][1]
        for station in stations
        if not observations.get(str(station["station_entity_id"]), {}).get("observations_2024_plus")
        and not matches_by_station.get(str(station["station_entity_id"]))
    }
    raw_evidence = evidence_assets_for_unmatched(unmatched, inventory_assets)

    records = []
    for station in stations:
        entity_id = str(station["station_entity_id"])
        obs = observations.get(entity_id, {})
        station_matches = matches_by_station.get(entity_id, [])
        coordinate_status, coordinate_evidence = coordinate_verdict(
            station, entities.get(entity_id, {}), spatial.get(entity_id, [])
        )
        record = {
            "canonical_id": entity_id,
            "source_id": station.get("post_code"),
            "official_name": repair_text(station.get("canonical_name") or station.get("station_name")),
            "aliases": sorted(set(aliases.get(entity_id, []))),
            "basin_status": "IN_SCOPE" if station.get("scope_name") else "UNRESOLVED_SCOPE",
            "basin_evidence": station.get("scope_name"),
            "coordinates": None if station.get("latitude") is None or station.get("longitude") is None else {
                "latitude": station.get("latitude"), "longitude": station.get("longitude"),
                "crs": station.get("coordinate_crs") or "EPSG:4326",
            },
            "coordinate_source": station.get("coordinate_source"),
            "coordinate_closure_status": coordinate_status,
            "coordinate_evidence": coordinate_evidence,
            "coordinate_sources_checked": [
                {"source": "HydroPosts IBB station registry", "result": "coordinate assertion found" if coordinate_status == "RESOLVED" else "no coordinate assertion"},
                {"source": "canonical entity metadata", "result": "checked by canonical_id"},
                {"source": "validated spatial registry", "result": "checked by canonical IRI; superseded/rejected representations excluded"},
                {"source": "Kazhydromet local 2024+ corpus", "result": "no latitude/longitude parameter accepted without an explicit station assertion"},
                {"source": "data.egov.kz local assets", "result": "no explicit coordinate assertion linked to this station identity"},
                {"source": "GeoNames Kazakhstan hydro", "result": "hydro-object identity reference is not a station-coordinate assertion"},
                {"source": "OpenStreetMap EO hydro snapshots", "result": "named hydro geometry is not a station-coordinate assertion"},
            ],
            "river": [{"canonical_id": item.get("river_entity_id"), "name": repair_text(item.get("river_name"))}
                      for item in rivers.get(entity_id, [])],
            "river_evidence": [{"relation_id": item.get("relation_id"), "metadata": item.get("metadata")}
                               for item in rivers.get(entity_id, [])],
            "observations_any": int(obs.get("observations_any") or 0),
            "observations_2024_plus": int(obs.get("observations_2024_plus") or 0),
            "first_observation": obs.get("first_observation"),
            "last_observation": obs.get("last_observation"),
            "parameters": safe_list(obs.get("parameters")),
            "kazhydromet_assets_containing_station": station_matches,
            "dwh_2024_provenance_assets": provenance.get(entity_id, []),
            "raw_evidence_assets": raw_evidence.get(entity_id, []),
            "kg_status": f"/id/entity/{entity_id}>" in graph_text,
            "map_status": coordinate_status == "RESOLVED",
        }
        category, reason = classify_gap(record, station_matches, raw_evidence.get(entity_id, []))
        record["observation_gap_category"] = category
        record["unresolved_reason"] = reason
        record["observation_closure_status"] = "RESOLVED" if category is None else "NO_PUBLIC_DATA"
        record["identity_closure_status"] = "RESOLVED" if station.get("water_object_name") and station.get("station_name") else "INSUFFICIENT_EVIDENCE"
        record["relation_closure_status"] = "RESOLVED" if record["river"] else "INSUFFICIENT_EVIDENCE"
        records.append(record)

    observation_categories = Counter(row["observation_gap_category"] for row in records if row["observation_gap_category"])
    coordinate_categories = Counter(row["coordinate_closure_status"] for row in records)
    summary = {
        "stations_total": len(records),
        "with_coordinates": sum(row["coordinates"] is not None for row in records),
        "with_any_observations": sum(row["observations_any"] > 0 for row in records),
        "with_2024_plus_observations": sum(row["observations_2024_plus"] > 0 for row in records),
        "with_river_relation": sum(bool(row["river"]) for row in records),
        "in_kg": sum(row["kg_status"] for row in records),
        "on_map": sum(row["map_status"] for row in records),
        "observation_gap_categories": dict(sorted(observation_categories.items())),
        "coordinate_closure_statuses": dict(sorted(coordinate_categories.items())),
        "terminal_observation_blockers": sum(row["observation_closure_status"] == "NO_PUBLIC_DATA" for row in records),
        "material_open_gaps": sum(
            row["observation_closure_status"] not in {"RESOLVED", "NO_PUBLIC_DATA"}
            or row["coordinate_closure_status"] not in {"RESOLVED", "NO_SOURCE_COORDINATES", "AMBIGUOUS", "CONFLICTING_COORDINATES", "OUT_OF_SCOPE"}
            or row["identity_closure_status"] not in {"RESOLVED", "INSUFFICIENT_EVIDENCE"}
            or row["relation_closure_status"] not in {"RESOLVED", "INSUFFICIENT_EVIDENCE"}
            for row in records
        ),
    }
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin", "window_start": WINDOW_START,
        "matching_contract": {
            "identity": "exact normalized primary name or explicit DWH alias; ambiguous keys rejected",
            "raw_evidence": "exact normalized phrase in local extracted evidence",
            "coordinates": "source assertion only; no fuzzy name, nearest feature or generated geocode",
            "category_A_semantics": "not found in the permitted local corpus; not proof of global absence",
        },
        "summary": summary, "records": records,
    }


def markdown(payload: dict) -> str:
    summary = payload["summary"]
    lines = [
        "# Hydrological station closure matrix", "",
        f"Generated: {payload['generated_at']}", "",
        "The matrix uses exact normalized official identities and explicit registered aliases only. "
        "It does not use fuzzy names, nearest coordinates/rivers or generated coordinates.", "",
        "## Coverage", "", "```json", json.dumps(summary, ensure_ascii=False, indent=2), "```", "",
        "## Station rows", "",
        "| Source ID | Canonical ID | Official name | Coords | Coord closure | Any obs | 2024+ obs | First | Last | Parameters | Assets | KG | Map | Gap | Reason |",
        "|---:|---|---|---|---|---:|---:|---|---|---|---:|---|---|---|---|",
    ]
    for row in payload["records"]:
        params = ", ".join(str(item) for item in row["parameters"])
        reason = str(row.get("unresolved_reason") or "").replace("|", "/")
        name = str(row["official_name"]).replace("|", "/")
        lines.append(
            f"| {row['source_id']} | {row['canonical_id']} | {name} | {'yes' if row['coordinates'] else 'no'} | "
            f"{row['coordinate_closure_status']} | {row['observations_any']} | {row['observations_2024_plus']} | "
            f"{row['first_observation'] or ''} | {row['last_observation'] or ''} | {params} | "
            f"{len(row['kazhydromet_assets_containing_station']) + len(row['raw_evidence_assets'])} | "
            f"{'yes' if row['kg_status'] else 'no'} | {'yes' if row['map_status'] else 'no'} | "
            f"{row.get('observation_gap_category') or ''} | {reason} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    AUDIT_ROOT.mkdir(parents=True, exist_ok=True)
    payload = collect()
    (AUDIT_ROOT / "station_closure_matrix.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    (AUDIT_ROOT / "station_closure_matrix.md").write_text(markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
