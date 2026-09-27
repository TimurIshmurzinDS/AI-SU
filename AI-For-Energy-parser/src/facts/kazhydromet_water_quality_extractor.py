from __future__ import annotations

import re
from collections import defaultdict

from src.extraction.evidence_models import EvidenceUnit
from src.facts.models import CandidateFact, FactEvidenceRef
from src.ingestion.models import SourceAsset


ANALYTE_PARAMETERS = {
    "магний": "magnesium",
    "хпк": "chemical_oxygen_demand",
    "сульфаты": "sulphates",
    "фосфор общий": "total_phosphorus",
    "бпк 5": "biochemical_oxygen_demand_5d",
    "бпк5": "biochemical_oxygen_demand_5d",
    "взвешенные вещества": "suspended_solids",
    "аммоний ион": "ammonium",
    "ионы аммония": "ammonium",
    "железо общее": "total_iron",
    "сухой остаток": "total_dissolved_solids",
    "минерализация": "mineralization",
    "медь": "copper",
    "медь растворенная": "dissolved_copper",
    "цинк": "zinc",
    "нитрит анион": "nitrite",
    "нефтепродукты": "petroleum_products",
    "свинец": "lead",
    "сумма ионов": "sum_ions",
}


def _repair_text(value: object) -> str:
    """Repair the UTF-8-as-Windows-1251 mojibake found in older PDF evidence."""
    text = str(value or "").replace("\n", " ").strip()
    for encoding in ("cp1251", "latin1"):
        try:
            repaired = text.encode(encoding).decode("utf-8")
        except (UnicodeError, LookupError):
            continue
        if repaired.count("Р") + repaired.count("С") < text.count("Р") + text.count("С"):
            return " ".join(repaired.split())
    return " ".join(text.split())


def _key(value: object) -> str:
    return " ".join(_repair_text(value).casefold().split())


def _number(value: object) -> float | None:
    text = _repair_text(value).replace(" ", "").replace(",", ".")
    match = re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text)
    return float(text) if match else None


def _entity(value: object) -> tuple[str, str] | None:
    text = _repair_text(value)
    if not text or text.casefold() == "none":
        return None
    text = re.sub(r"^(река|р\.)\s*", "", text, flags=re.I).strip(" .")
    reservoir = bool(re.match(r"^(вдхр|водохранилище)", text, flags=re.I))
    if reservoir:
        text = re.sub(r"^(вдхр\.?|водохранилище)\s*", "", text, flags=re.I).strip(" .")
        return f"водохранилище {text}", "reservoir"
    return f"река {text}", "river"


def _column(columns: list[str], phrase: str) -> str | None:
    wanted = phrase.casefold()
    return next((column for column in columns if wanted in _key(column)), None)


class KazhydrometWaterQualityExtractor:
    """Extract the explicit surface-water summary tables from ecology bulletins."""

    def extract(self, asset: SourceAsset, units: list[EvidenceUnit]) -> list[CandidateFact]:
        groups: dict[str, list[EvidenceUnit]] = defaultdict(list)
        for unit in units:
            if unit.kind != "table_row" or not isinstance(unit.content, dict):
                continue
            table_id = unit.content.get("table_id") or unit.metadata.get("table_id")
            if table_id:
                groups[str(table_id)].append(unit)

        facts: list[CandidateFact] = []
        for table_id, rows in groups.items():
            rows.sort(key=lambda item: (
                item.locator.row if item.locator and item.locator.row is not None else 10**9
            ))
            first_values = rows[0].content.get("values") or {}
            columns = list(rows[0].content.get("columns") or first_values.keys())
            entity_column = _column(columns, "наименование водного объекта")
            parameter_column = _column(columns, "параметры")
            concentration_column = _column(columns, "концентра")
            unit_column = _column(columns, "ед. изм") or _column(columns, "ед.изм")
            class_column = _column(columns, "класс качества воды")
            if not entity_column or not class_column:
                continue

            current_class_column = class_column
            year_token = str(asset.publication_date.year) if asset.publication_date else ""
            for unit in rows[:3]:
                values = unit.content.get("values") or {}
                for column, value in values.items():
                    if year_token and year_token in _repair_text(value):
                        current_class_column = str(column)

            table_units = {
                _repair_text((row.content.get("values") or {}).get(unit_column))
                for row in rows if unit_column
            } - {""}
            table_unit = next(iter(table_units)) if len(table_units) == 1 else ""
            current_entity: tuple[str, str] | None = None
            current_unit = ""
            for unit in rows:
                values = unit.content.get("values") or {}
                explicit_entity = _entity(values.get(entity_column))
                if explicit_entity:
                    current_entity = explicit_entity
                if current_entity is None:
                    continue
                entity_raw, entity_type = current_entity
                evidence = [FactEvidenceRef(
                    evidence_id=unit.evidence_id,
                    kind=unit.kind,
                    locator=unit.locator,
                )]

                if explicit_entity:
                    class_text = _repair_text(values.get(current_class_column))
                    class_match = re.search(r"\b([1-5])\s*класс", class_text, flags=re.I)
                    if class_match:
                        facts.append(CandidateFact(
                            asset_id=asset.asset_id,
                            domain="water_quality",
                            entity_type=entity_type,
                            entity_raw=entity_raw,
                            entity_key=_key(entity_raw),
                            parameter="water_quality_class",
                            value=int(class_match.group(1)),
                            value_text=class_text,
                            observation_date=asset.publication_date,
                            region=asset.region_hint,
                            confidence=0.98,
                            extraction_method="kazhydromet_water_quality_table",
                            evidence=evidence,
                            metadata={"table_id": table_id},
                        ))

                analyte_raw = _repair_text(values.get(parameter_column)) if parameter_column else ""
                analyte = ANALYTE_PARAMETERS.get(_key(analyte_raw))
                concentration = _number(values.get(concentration_column)) if concentration_column else None
                explicit_unit = _repair_text(values.get(unit_column)) if unit_column else ""
                if explicit_unit:
                    current_unit = explicit_unit
                unit_raw = explicit_unit or current_unit or table_unit
                unit_key = _key(unit_raw).replace("³", "3")
                unit_is_mg_dm3 = unit_key in {"мг/дм3", "мг/дм 3", "mg/dm3"}
                if analyte and concentration is not None and unit_is_mg_dm3:
                    facts.append(CandidateFact(
                        asset_id=asset.asset_id,
                        domain="water_quality",
                        entity_type=entity_type,
                        entity_raw=entity_raw,
                        entity_key=_key(entity_raw),
                        parameter=analyte,
                        value=concentration,
                        value_text=_repair_text(values.get(concentration_column)),
                        unit="mg/dm3",
                        observation_date=asset.publication_date,
                        region=asset.region_hint,
                        confidence=0.97,
                        extraction_method="kazhydromet_water_quality_table",
                        evidence=evidence,
                        metadata={
                            "table_id": table_id,
                            "analyte_raw": analyte_raw,
                            "source_unit": unit_raw,
                            "source_unit_inherited_from_merged_cell": bool(not explicit_unit and unit_raw),
                            "source_unit_evidence_level": (
                                "ROW" if explicit_unit else "PREVIOUS_MERGED_CELL" if current_unit else "UNIQUE_TABLE_UNIT"
                            ),
                        },
                    ))
        return facts
