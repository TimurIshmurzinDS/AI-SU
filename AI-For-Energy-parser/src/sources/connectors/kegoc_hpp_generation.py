"""Project official KEGOC annual plant generation into basin HPP layers."""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.canonical.entity_registry import EntityRegistry
from src.dwh.db import connect
from src.dwh.energy_assets import sync_energy_assets
from src.extraction.store import ExtractedStore
from src.storage.catalog import AssetCatalog


SOURCE_NAME = "KEGOC"
OUTPUT_ROOT = Path("storage/bronze/normalized/kegoc_hpp_generation")
REGIONS = {
    "алматинская область": "Almaty Region",
    "жетысуская область": "Jetisu Region",
    "область жетісу": "Jetisu Region",
}

# Rows with owner-qualified names are intentionally mapped to already curated
# basin HPP identities.  This avoids fuzzy name/proximity merges.
EXISTING_MATCHES = [
    ("гэс-2 тоо \"каскад каратальских", "Каратальская ГЭС-2"),
    ("гэс-3 тоо \"каскад каратальских", "Каратальская ГЭС-3"),
    ("гэс-4 тоо \"каскад каратальских", "Каратальская ГЭС-4"),
    ("капшагайская гэс", "Kapshagay hydroelectric plant"),
    ("мойнакская гэс", "Moynak hydroelectric plant"),
    ("талгарская гэс", "ГЭС при ТОО «Алматы инжиниринг» [строка реестра 22]"),
    ("исыкская гэс-1", "ГЭС при ТОО «Гидро-Пауэр» [строка реестра 70]"),
    ("исыкская гэс-2", "ГЭС при ТОО «Казэлектро энергия» [строка реестра 4]"),
    ("исыкская гэс-3", "ГЭС при ТОО «Энергия Әлемі» [строка реестра 5]"),
    ("медеу-2", "ГЭС-2"),
    ("ec energy qazaqstan", "ГЭС при ТОО «EC Energy Qazaqstan» [строка реестра 21]"),
    ("каргалы", "ГЭС при ТОО «ВЭС Толкын» [строка реестра 156]"),
    ("какпакская", "ГЭС при ТОО «Конаев и компания» [строка реестра 134]"),
    ("аксу-1", "Аксу ГЭС"),
    ("верх-басканская-1", "Верхне-Басканская ГЭС"),
    ("верхне басканская гэс-2,3", "ГЭС при ТОО «BaskanPOWER» [строка реестра 16]"),
    ("лепсы-2", "ГЭС Лепсы"),
    ("коринская гэс-3", "Коринская ГЭС-3"),
    ("коринская гэс", "Коринская ГЭС"),
    ("каскад каратальских гэс\"", "ГЭС при ТОО «Каскад Каратальских ГЭС» [строка реестра 103]"),
]


SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS fact_hydropower_generation_annual (
        station_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id) ON DELETE CASCADE,
        year INTEGER NOT NULL,
        generation_value DOUBLE PRECISION NOT NULL,
        generation_unit TEXT NOT NULL,
        source_name TEXT NOT NULL,
        source_asset_id TEXT,
        source_table_id TEXT,
        source_row INTEGER,
        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (station_entity_id, year, source_name)
    )
    """,
    """
    CREATE OR REPLACE VIEW vw_hydropower_generation_annual AS
    SELECT e.canonical_name AS station_name, g.*
    FROM fact_hydropower_generation_annual g
    JOIN dim_entity e ON e.entity_id = g.station_entity_id
    """,
]


def _cell(row, index: int) -> str:
    if index >= len(row):
        return ""
    return str(row[index].raw_value or "").strip()


def _number(value: str) -> float | None:
    try:
        return float(value.replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def _kegoc_assets():
    for asset in AssetCatalog().iter_assets():
        profile = str(
            ((asset.metadata or {}).get("discovery_metadata") or {}).get("source_profile")
            or ""
        ).casefold()
        if str(asset.source_name or "").casefold() == "kegoc" or profile == "kegoc":
            yield asset


def _extract(asset) -> tuple[list[dict], list[dict]]:
    document = ExtractedStore().load(asset.asset_id)
    all_text = "\n".join(block.text for block in document.text_blocks)
    if not (
        "Сравнение выработки электрической энергии за 2024 и" in all_text
        and "2025 года" in all_text
        and "млн. кВтч" in all_text
    ):
        return [], []

    current_region = None
    rows: list[dict] = []
    skipped: list[dict] = []
    for table in document.tables:
        candidates = [[type("Cell", (), {"raw_value": value})() for value in table.columns]]
        candidates.extend(table.rows)
        for row_index, row in enumerate(candidates):
            name = _cell(row, 0)
            normalized = name.casefold().strip()
            if normalized in REGIONS:
                current_region = REGIONS[normalized]
                continue
            if normalized.endswith("область") and normalized not in REGIONS:
                current_region = None
                continue
            if current_region not in set(REGIONS.values()) or "гэс" not in normalized:
                continue
            if "нетто" in normalized or normalized == "каскад гэс ао \"алэс\"":
                skipped.append({"name": name, "reason": "AGGREGATE_NOT_FACILITY"})
                continue
            values = {2024: _number(_cell(row, 1)), 2025: _number(_cell(row, 2))}
            if not any(value is not None for value in values.values()):
                skipped.append({"name": name, "reason": "NO_NUMERIC_GENERATION"})
                continue
            rows.append({
                "raw_name": name,
                "region": current_region,
                "values": values,
                "source_table_id": table.table_id,
                "source_row": row_index,
            })
    return rows, skipped


def _select_document():
    candidates = []
    for asset in _kegoc_assets():
        try:
            rows, skipped = _extract(asset)
        except FileNotFoundError:
            continue
        if rows:
            candidates.append((len(rows), asset.retrieved_at, asset, rows, skipped))
    if not candidates:
        raise RuntimeError("NO_KEGOC_ANNUAL_GENERATION_TABLE")
    # Prefer the earliest raw asset when byte-identical documents were
    # discovered more than once.  That asset is the deterministic SHA winner
    # used by the source-closure pass, so downstream provenance never points
    # at a later duplicate.
    best_row_count = max(item[0] for item in candidates)
    winners = [item for item in candidates if item[0] == best_row_count]
    return min(winners, key=lambda item: item[1])[2:]


def _target_name(raw_name: str) -> str | None:
    normalized = raw_name.casefold().replace("«", '"').replace("»", '"')
    for marker, target in EXISTING_MATCHES:
        if marker in normalized:
            return target
    return None


def load() -> dict:
    asset, rows, skipped = _select_document()
    registry = EntityRegistry()
    by_name = {entity.canonical_name: entity for entity in registry.all()}
    projected = []
    created = matched = 0

    for row in rows:
        target = _target_name(row["raw_name"])
        existing = by_name.get(target) if target else None
        identity_name = existing.canonical_name if existing else row["raw_name"]
        entity, was_created = registry.get_or_create(
            raw_name=row["raw_name"],
            identity_name=identity_name,
            entity_type="hydropower_plant",
            region=existing.region if existing else row["region"],
            asset_id=asset.asset_id,
            source_name=SOURCE_NAME,
            evidence_ids=[f"{row['source_table_id']}:row:{row['source_row']}"],
            metadata_updates={
                "scope": "ili-balkhash",
                "scope_status": "IN_SCOPE",
                "kegoc_generation_region": row["region"],
                "technology": "Hydropower",
                "source_type": "official_system_operator_generation",
            },
        )
        created += int(was_created)
        matched += int(not was_created)
        row["entity_id"] = entity.entity_id
        row["canonical_name"] = entity.canonical_name
        projected.append(row)

    registry.save()
    sync_energy_assets()
    inserted = 0
    with connect() as conn:
        with conn.cursor() as cur:
            for statement in SCHEMA:
                cur.execute(statement)
            for row in projected:
                for year, value in row["values"].items():
                    if value is None:
                        continue
                    cur.execute(
                        """
                        INSERT INTO fact_hydropower_generation_annual (
                            station_entity_id, year, generation_value, generation_unit,
                            source_name, source_asset_id, source_table_id, source_row, metadata
                        ) VALUES (%s,%s,%s,'million_kWh',%s,%s,%s,%s,%s::jsonb)
                        ON CONFLICT (station_entity_id, year, source_name) DO UPDATE SET
                            generation_value=EXCLUDED.generation_value,
                            generation_unit=EXCLUDED.generation_unit,
                            source_asset_id=EXCLUDED.source_asset_id,
                            source_table_id=EXCLUDED.source_table_id,
                            source_row=EXCLUDED.source_row,
                            metadata=EXCLUDED.metadata,
                            updated_at=NOW()
                        """,
                        (
                            row["entity_id"], year, value, SOURCE_NAME, asset.asset_id,
                            row["source_table_id"], row["source_row"],
                            json.dumps({"scope": "ILE_BALKHASH", "raw_name": row["raw_name"]}, ensure_ascii=False),
                        ),
                    )
                    inserted += 1
        conn.commit()

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    output = OUTPUT_ROOT / f"{asset.asset_id}.json"
    payload = {
        "source_name": SOURCE_NAME,
        "source_asset_id": asset.asset_id,
        "record_count": len(projected),
        "generation_observations": inserted,
        "unit": "million_kWh",
        "scope": "ILE_BALKHASH",
        "created_entities": created,
        "matched_entities": matched,
        "records": projected,
        "skipped": skipped,
    }
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {**payload, "output": str(output)}


if __name__ == "__main__":
    print(json.dumps(load(), ensure_ascii=False, indent=2))
