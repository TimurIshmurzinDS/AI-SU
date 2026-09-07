from __future__ import annotations

import math
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text

from .service import (
    GRAPH_SEMANTIC,
    catalog as service_catalog,
    engine as service_engine,
    humanize as service_humanize,
    q as quote_identifier,
    short_iri as service_short_iri,
    sparql as service_sparql,
)

LAT_NAMES = ("latitude", "lat")
LON_NAMES = ("longitude", "lon", "lng", "long")
WKT_NAMES = ("location_wkt", "wkt", "geometry_wkt")
LABEL_NAMES = (
    "facility_name",
    "station_name",
    "entity_name",
    "canonical_name",
    "project_name",
    "name",
    "label",
    "title",
    "river_name",
    "reservoir_name",
    "lake_name",
)
TYPE_NAMES = (
    "entity_type",
    "facility_type",
    "station_type",
    "object_type",
    "feature_type",
    "type",
    "category",
    "technology_name",
    "technology_type",
    "hydropower_type",
)
ID_NAMES = (
    "facility_id",
    "station_id",
    "entity_id",
    "object_id",
    "id",
    "gem_location_id",
)

POINT_RE = re.compile(
    r"POINT\s*(?:Z\s*)?\(\s*"
    r"(-?\d+(?:\.\d+)?)\s+"
    r"(-?\d+(?:\.\d+)?)"
    r"(?:\s+-?\d+(?:\.\d+)?)?\s*\)",
    re.I,
)

DWH_MAP_DATASETS = {
    "vw_hydro_scope_map_points",
    "vw_hydrological_station_map",
}


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _find_column(
    columns: set[str],
    candidates: tuple[str, ...],
) -> str | None:
    lower_map = {column.lower(): column for column in columns}
    for candidate in candidates:
        if candidate in lower_map:
            return lower_map[candidate]
    return None


def _category(
    label: str,
    type_value: str,
    dataset: str,
) -> tuple[str, str]:
    value = " ".join(
        [label or "", type_value or "", dataset or ""]
    ).lower()

    # Dataset semantics are stronger than words in a station label.  Some
    # hydropost names mention a nearby HPP and must remain hydropost markers.
    if dataset.lower() == "vw_hydrological_station_map":
        return "station", "Гидропост"

    if any(
        token in value
        for token in ("hydropower", "hydroelectric", "гэс", "hpp")
    ):
        return "hpp", "ГЭС"

    if any(
        token in value
        for token in (
            "hydrologicalstation",
            "hydrological station",
            "hydropost",
            "hydro post",
            "гидропост",
            "gauge",
            "gauging",
        )
    ):
        return "station", "Гидропост"

    if "reservoir" in value or "водохранили" in value:
        return "reservoir", "Водохранилище"

    if "river" in value or "река" in value:
        return "river", "Река"

    if "lake" in value or "озеро" in value:
        return "lake", "Озеро"

    if any(
        token in value
        for token in ("station", "sensor", "monitoring point")
    ):
        return "station", "Станция наблюдений"

    return "other", "Другой объект"


def _properties(row: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "key": key,
            "label": service_humanize(key),
            "value": _json_value(value),
        }
        for key, value in row.items()
    ]


def _coordinate_from_row(
    row: dict[str, Any],
    lat_field: str | None,
    lon_field: str | None,
    wkt_field: str | None,
) -> tuple[float, float] | None:
    if lat_field and lon_field:
        try:
            lat = float(row.get(lat_field))
            lon = float(row.get(lon_field))
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon
        except (TypeError, ValueError):
            pass

    if wkt_field:
        raw = row.get(wkt_field)
        if raw:
            match = POINT_RE.search(str(raw))
            if match:
                lon = float(match.group(1))
                lat = float(match.group(2))
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    return lat, lon

    return None


def dwh_map_features(limit: int = 5000) -> list[dict[str, Any]]:
    eng = service_engine()
    try:
        metadata = service_catalog(include_counts=False)
        datasets = sorted(
            (
                item
                for item in metadata["datasets"]
                if item["name"] in DWH_MAP_DATASETS
            ),
            key=lambda item: (
                0 if item["name"] == "vw_hydro_scope_map_points" else 1,
                item["name"],
            ),
        )

        remaining = max(1, min(limit, 10000))
        features: list[dict[str, Any]] = []
        seen: set[tuple[str, int, int]] = set()

        with eng.connect() as conn:
            for dataset in datasets:
                if remaining <= 0:
                    break

                columns = {item["name"] for item in dataset["columns"]}
                lat_field = _find_column(columns, LAT_NAMES)
                lon_field = _find_column(columns, LON_NAMES)
                wkt_field = _find_column(columns, WKT_NAMES)

                if not ((lat_field and lon_field) or wkt_field):
                    continue

                q_table = quote_identifier(eng, dataset["name"])
                per_dataset = min(remaining, 2500)

                try:
                    rows = [
                        dict(row._mapping)
                        for row in conn.execute(
                            text(
                                f"SELECT * FROM {q_table} "
                                f"LIMIT :limit"
                            ),
                            {"limit": per_dataset},
                        )
                    ]
                except Exception:
                    continue

                label_field = _find_column(columns, LABEL_NAMES)
                type_field = _find_column(columns, TYPE_NAMES)
                id_field = _find_column(columns, ID_NAMES)

                for index, row in enumerate(rows):
                    coordinate = _coordinate_from_row(
                        row,
                        lat_field,
                        lon_field,
                        wkt_field,
                    )
                    if not coordinate:
                        continue

                    lat, lon = coordinate
                    label = (
                        str(row.get(label_field))
                        if label_field and row.get(label_field) not in (None, "")
                        else dataset["label"]
                    )
                    type_value = (
                        str(row.get(type_field))
                        if type_field and row.get(type_field) not in (None, "")
                        else dataset["label"]
                    )

                    category, category_label = _category(
                        label,
                        type_value,
                        dataset["name"],
                    )

                    signature = (
                        label.casefold(),
                        round(lat * 100000),
                        round(lon * 100000),
                    )
                    if signature in seen:
                        continue
                    seen.add(signature)

                    raw_id = row.get(id_field) if id_field else None
                    feature_id = (
                        f"dwh:{dataset['name']}:"
                        f"{raw_id if raw_id is not None else index}"
                    )

                    features.append(
                        {
                            "id": feature_id,
                            "label": label,
                            "type": type_value,
                            "category": category,
                            "category_label": category_label,
                            "lat": lat,
                            "lon": lon,
                            "source": "PostgreSQL DWH",
                            "source_kind": "dwh",
                            "dataset": dataset["name"],
                            "dataset_label": dataset["label"],
                            "properties": _properties(row),
                        }
                    )

                    remaining -= 1
                    if remaining <= 0:
                        break

        return features
    finally:
        eng.dispose()


def graph_map_features(limit: int = 3000) -> list[dict[str, Any]]:
    rows = service_sparql(
        f"""
        PREFIX rdf:
          <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
        PREFIX rdfs:
          <http://www.w3.org/2000/01/rdf-schema#>
        PREFIX geo:
          <http://www.w3.org/2003/01/geo/wgs84_pos#>

        SELECT
          ?s
          (SAMPLE(?labelValue) AS ?label)
          (SAMPLE(?typeValue) AS ?type)
          ?lat
          ?lon
        WHERE {{
          GRAPH <{GRAPH_SEMANTIC}> {{
            ?s geo:lat ?lat ;
               geo:long ?lon .

            OPTIONAL {{ ?s rdfs:label ?labelValue . }}
            OPTIONAL {{ ?s rdf:type ?typeValue . }}
          }}
        }}
        GROUP BY ?s ?lat ?lon
        LIMIT {max(1, min(limit, 10000))}
        """
    )

    features: list[dict[str, Any]] = []

    for index, row in enumerate(rows):
        try:
            lat = float(row.get("lat"))
            lon = float(row.get("lon"))
        except (TypeError, ValueError):
            continue

        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue

        iri = row.get("s") or ""
        label = row.get("label") or service_short_iri(iri) or f"Entity {index + 1}"
        type_iri = row.get("type") or ""
        type_value = service_short_iri(type_iri) or "Entity"
        category, category_label = _category(
            label,
            type_value,
            "graphdb",
        )

        features.append(
            {
                "id": f"kg:{iri}",
                "iri": iri,
                "label": label,
                "type": type_value,
                "category": category,
                "category_label": category_label,
                "lat": lat,
                "lon": lon,
                "source": "GraphDB",
                "source_kind": "graphdb",
                "dataset": GRAPH_SEMANTIC,
                "dataset_label": "Semantic Knowledge Graph",
                "properties": [
                    {"key": "iri", "label": "IRI", "value": iri},
                    {"key": "type", "label": "Тип", "value": type_value},
                    {"key": "latitude", "label": "Широта", "value": lat},
                    {"key": "longitude", "label": "Долгота", "value": lon},
                ],
            }
        )

    return features


def map_features(limit: int = 7000) -> dict[str, Any]:
    limit = max(1, min(limit, 10000))

    dwh_features = dwh_map_features(limit)
    remaining = max(0, limit - len(dwh_features))

    graph_features: list[dict[str, Any]] = []
    graph_error = None

    if remaining:
        try:
            graph_features = graph_map_features(remaining)
        except Exception as exc:
            graph_error = str(exc)

    signatures = {
        (
            item["label"].casefold(),
            round(item["lat"] * 100000),
            round(item["lon"] * 100000),
        )
        for item in dwh_features
    }

    merged = list(dwh_features)

    for item in graph_features:
        signature = (
            item["label"].casefold(),
            round(item["lat"] * 100000),
            round(item["lon"] * 100000),
        )
        if signature in signatures:
            continue
        merged.append(item)

    counts: dict[str, int] = {}
    for item in merged:
        counts[item["category"]] = counts.get(item["category"], 0) + 1

    return {
        "features": merged,
        "count": len(merged),
        "categories": counts,
        "dwh_count": len(dwh_features),
        "graph_count": len(graph_features),
        "graph_error": graph_error,
    }
