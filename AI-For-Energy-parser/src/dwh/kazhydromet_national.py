from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from src.canonical.normalization import normalized_entity_name
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.hydroposts_ibb import ensure_schema
from src.dwh.ids import alias_id, parameter_id, source_id


SOURCE_NAME = "kazhydromet-national-map"
SOURCE_URL = "http://ecodata.kz:3838/app_dg_map_ru/"
ENTITY_NAMESPACE = uuid.UUID("2700d49b-2e8d-4c85-b7a6-57c08059a31a")

PARAMETERS = {
    "dangerous_level_cm": ("dangerous_level", "cm"),
    "adverse_level_cm": ("adverse_level", "cm"),
    "water_level_cm": ("water_level", "cm"),
    "discharge_m3_s": ("discharge", "m3/s"),
    "water_temperature_c": ("water_temperature", "degC"),
    "water_state_code": ("water_state_code", "code"),
}


def _stable(prefix: str, value: str, *, length: int = 32) -> str:
    return prefix + hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]


def _entity_id(source_feature_id: str) -> str:
    return "ent_" + uuid.uuid5(ENTITY_NAMESPACE, source_feature_id).hex


def _post_code(source_feature_id: str) -> int:
    # Existing curated codes are short official integers. Keep synthetic,
    # source-stable identifiers in a separate high range without collisions.
    digest = int(hashlib.sha256(source_feature_id.encode("utf-8")).hexdigest()[:12], 16)
    return 1_000_000_000_000 + digest


def _water_object_name(name: str) -> str | None:
    parts = re.split(r"\s+[\-–—]\s+", name.strip(), maxsplit=1)
    if len(parts) != 2:
        return None
    value = re.sub(
        r"^(?:р\.?|река|оз\.?|озеро|вдхр\.?|водохранилище)\s*",
        "",
        parts[0],
        flags=re.IGNORECASE,
    ).strip()
    return value or None


def prepare_national_publication(path: str | Path) -> dict[str, Any]:
    source_path = Path(path)
    content = source_path.read_bytes()
    payload = json.loads(content.decode("utf-8"))
    metadata = payload.get("metadata") or {}
    if (
        payload.get("type") != "FeatureCollection"
        or metadata.get("country_code") != "KZ"
        or metadata.get("review_status") != "SOURCE_PUBLISHED"
    ):
        raise ValueError("National hydropost publication is not source-published Kazakhstan data")

    checksum = hashlib.sha256(content).hexdigest()
    asset_id = f"asset_kazhydromet_national_{checksum[:24]}"
    stations: list[dict[str, Any]] = []
    observations: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for feature in payload.get("features") or []:
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates") or []
        properties = feature.get("properties") or {}
        source_feature_id = str(feature.get("id") or "").strip()
        name = str(properties.get("name") or "").strip()
        if geometry.get("type") != "Point" or len(coordinates) < 2 or not source_feature_id or not name:
            continue
        lon, lat = float(coordinates[0]), float(coordinates[1])
        if not (39 <= lat <= 56.5 and 45 <= lon <= 88.5):
            continue
        entity_id = _entity_id(source_feature_id)
        if entity_id in seen_ids:
            continue
        seen_ids.add(entity_id)
        observation_date = date.fromisoformat(properties["observation_date"]) if properties.get("observation_date") else None
        stations.append({
            "entity_id": entity_id,
            "source_feature_id": source_feature_id,
            "post_code": _post_code(source_feature_id),
            "canonical_name": name,
            "normalized_name": normalized_entity_name(name),
            "station_type": str(properties.get("station_type") or "hydrological_station"),
            "basin_id": str(properties.get("basin_id") or "").strip() or None,
            "water_object_name": _water_object_name(name),
            "latitude": lat,
            "longitude": lon,
            "observation_date": observation_date,
            "metadata": properties,
        })
        for source_key, (parameter, unit) in PARAMETERS.items():
            raw = properties.get(source_key)
            if raw is None:
                continue
            value = float(raw)
            observations.append({
                "canonical_fact_id": _stable(
                    "fact_",
                    f"{SOURCE_NAME}|{source_feature_id}|{parameter}|{observation_date}",
                ),
                "entity_id": entity_id,
                "source_feature_id": source_feature_id,
                "parameter": parameter,
                "unit": unit,
                "value": value,
                "observation_date": observation_date,
                "basin_id": str(properties.get("basin_id") or "").strip() or None,
            })

    return {
        "asset_id": asset_id,
        "checksum": checksum,
        "source_path": str(source_path),
        "metadata": metadata,
        "stations": stations,
        "observations": observations,
    }


def import_national_publication(
    path: str | Path,
    config: DWHConfig | None = None,
) -> dict[str, int | str]:
    bundle = prepare_national_publication(path)
    config = config or DWHConfig.from_env()
    ensure_schema(config)
    src_id = source_id(SOURCE_NAME)
    asset_id_value = str(bundle["asset_id"])
    metadata = bundle["metadata"]

    with connect(config) as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO dim_source(source_id,source_name,source_type,base_url,metadata,updated_at)
                    VALUES (%s,%s,'official_dynamic_map',%s,%s::jsonb,NOW())
                    ON CONFLICT (source_id) DO UPDATE SET
                      source_name=EXCLUDED.source_name,source_type=EXCLUDED.source_type,
                      base_url=EXCLUDED.base_url,metadata=EXCLUDED.metadata,updated_at=NOW()
                    """,
                    (src_id, SOURCE_NAME, metadata.get("source_url") or SOURCE_URL,
                     json.dumps(metadata, ensure_ascii=False)),
                )
                cur.execute(
                    """
                    INSERT INTO dim_document(
                      asset_id,source_id,original_filename,source_url,detected_format,
                      detected_mime_type,sha256,bronze_path,retrieved_at,metadata,updated_at
                    ) VALUES (%s,%s,%s,%s,'geojson','application/geo+json',%s,%s,%s,%s::jsonb,NOW())
                    ON CONFLICT (asset_id) DO UPDATE SET
                      sha256=EXCLUDED.sha256,bronze_path=EXCLUDED.bronze_path,
                      retrieved_at=EXCLUDED.retrieved_at,metadata=EXCLUDED.metadata,updated_at=NOW()
                    """,
                    (
                        asset_id_value, src_id, Path(str(bundle["source_path"])).name,
                        metadata.get("source_url") or SOURCE_URL, bundle["checksum"],
                        bundle["source_path"], metadata.get("retrieved_at"),
                        json.dumps(metadata, ensure_ascii=False),
                    ),
                )

                for station in bundle["stations"]:
                    entity_metadata = {
                        **station["metadata"],
                        "source_feature_id": station["source_feature_id"],
                        "source_name": SOURCE_NAME,
                        "basin_ids": [station["basin_id"]] if station["basin_id"] else [],
                    }
                    cur.execute(
                        """
                        INSERT INTO dim_entity(
                          entity_id,entity_type,canonical_name,normalized_name,status,metadata,updated_at
                        ) VALUES (%s,'hydrological_station',%s,%s,'ACTIVE',%s::jsonb,NOW())
                        ON CONFLICT (entity_id) DO UPDATE SET
                          canonical_name=EXCLUDED.canonical_name,normalized_name=EXCLUDED.normalized_name,
                          status='ACTIVE',metadata=EXCLUDED.metadata,updated_at=NOW()
                        """,
                        (station["entity_id"], station["canonical_name"], station["normalized_name"],
                         json.dumps(entity_metadata, ensure_ascii=False)),
                    )
                    normalized_alias = station["normalized_name"]
                    cur.execute(
                        """
                        INSERT INTO bridge_entity_alias(
                          alias_id,entity_id,alias,normalized_alias,source_id,asset_id,metadata
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb)
                        ON CONFLICT (alias_id) DO UPDATE SET metadata=EXCLUDED.metadata
                        """,
                        (
                            alias_id(entity_id=station["entity_id"], normalized_alias=normalized_alias, asset_id=asset_id_value),
                            station["entity_id"], station["canonical_name"], normalized_alias,
                            src_id, asset_id_value, json.dumps({"source_feature_id": station["source_feature_id"]}),
                        ),
                    )
                    cur.execute(
                        """
                        INSERT INTO dim_hydrological_station(
                          station_entity_id,post_code,basin,water_object_name,station_name,
                          station_kind,latitude,longitude,coordinate_crs,coordinate_source,
                          station_status,affiliation,source_name,metadata,updated_at
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'EPSG:4326',%s,'ACTIVE',%s,%s,%s::jsonb,NOW())
                        ON CONFLICT (station_entity_id) DO UPDATE SET
                          post_code=EXCLUDED.post_code,basin=EXCLUDED.basin,
                          water_object_name=EXCLUDED.water_object_name,station_name=EXCLUDED.station_name,
                          station_kind=EXCLUDED.station_kind,latitude=EXCLUDED.latitude,
                          longitude=EXCLUDED.longitude,coordinate_crs=EXCLUDED.coordinate_crs,
                          coordinate_source=EXCLUDED.coordinate_source,station_status=EXCLUDED.station_status,
                          affiliation=EXCLUDED.affiliation,source_name=EXCLUDED.source_name,
                          metadata=EXCLUDED.metadata,updated_at=NOW()
                        """,
                        (
                            station["entity_id"], station["post_code"], station["basin_id"],
                            station["water_object_name"], station["canonical_name"], station["station_type"],
                            station["latitude"], station["longitude"], "Kazhydromet published map marker",
                            "RSE Kazhydromet", SOURCE_NAME, json.dumps(entity_metadata, ensure_ascii=False),
                        ),
                    )

                for parameter, unit in sorted(set(
                    (row["parameter"], row["unit"]) for row in bundle["observations"]
                )):
                    cur.execute(
                        """
                        INSERT INTO dim_parameter(
                          parameter_id,domain,parameter_name,canonical_unit,value_type,metadata
                        ) VALUES (%s,'hydrology',%s,%s,'numeric',%s::jsonb)
                        ON CONFLICT (parameter_id) DO UPDATE SET
                          canonical_unit=EXCLUDED.canonical_unit,value_type='numeric',metadata=EXCLUDED.metadata
                        """,
                        (parameter_id("hydrology", parameter), parameter, unit,
                         json.dumps({"source": SOURCE_NAME})),
                    )

                for row in bundle["observations"]:
                    fact_metadata = {
                        "source_feature_id": row["source_feature_id"],
                        "basin_id": row["basin_id"],
                        "aggregation": "source_reported_daily_map_value",
                        "validation_status": "SOURCE_PUBLISHED",
                    }
                    cur.execute(
                        """
                        INSERT INTO fact_observation(
                          canonical_fact_id,entity_id,parameter_id,observation_date,value_numeric,
                          unit,domain,canonical_metadata,updated_at
                        ) VALUES (%s,%s,%s,%s,%s,%s,'hydrology',%s::jsonb,NOW())
                        ON CONFLICT (canonical_fact_id) DO UPDATE SET
                          observation_date=EXCLUDED.observation_date,
                          value_numeric=EXCLUDED.value_numeric,unit=EXCLUDED.unit,
                          canonical_metadata=EXCLUDED.canonical_metadata,updated_at=NOW()
                        """,
                        (
                            row["canonical_fact_id"], row["entity_id"],
                            parameter_id("hydrology", row["parameter"]), row["observation_date"],
                            row["value"], row["unit"], json.dumps(fact_metadata),
                        ),
                    )
                    cur.execute(
                        """
                        INSERT INTO fact_provenance(
                          canonical_fact_id,asset_id,source_id,evidence_id,validation_score,metadata
                        ) VALUES (%s,%s,%s,%s,1.0,%s::jsonb)
                        ON CONFLICT (canonical_fact_id,asset_id,evidence_id) DO UPDATE SET
                          validation_score=1.0,metadata=EXCLUDED.metadata
                        """,
                        (
                            row["canonical_fact_id"], asset_id_value, src_id,
                            f"{row['source_feature_id']}:{row['parameter']}",
                            json.dumps({"source_url": metadata.get("source_url") or SOURCE_URL}),
                        ),
                    )
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    return {
        "asset_id": asset_id_value,
        "stations_upserted": len(bundle["stations"]),
        "observations_upserted": len(bundle["observations"]),
    }
