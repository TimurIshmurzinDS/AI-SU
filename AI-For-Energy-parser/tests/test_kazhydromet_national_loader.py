from __future__ import annotations

import json
import inspect

from src.dwh.kazhydromet_national import import_national_publication, prepare_national_publication


def test_national_publication_prepares_stable_station_and_observation_rows(tmp_path):
    source = tmp_path / "stations.geojson"
    source.write_text(json.dumps({
        "type": "FeatureCollection",
        "metadata": {
            "country_code": "KZ",
            "review_status": "SOURCE_PUBLISHED",
            "source_url": "https://example.test/map",
            "retrieved_at": "2026-10-20T10:00:00Z",
        },
        "features": [{
            "type": "Feature",
            "id": "kazhydromet:station-1",
            "geometry": {"type": "Point", "coordinates": [76.9, 52.3]},
            "properties": {
                "name": "Р. Ертис — г. Павлодар",
                "station_type": "hydrological_station",
                "basin_id": "IRTYSH",
                "observation_date": "2026-10-20",
                "water_level_cm": 314,
                "discharge_m3_s": 654,
                "has_current_measurement": True,
            },
        }],
    }), encoding="utf-8")

    first = prepare_national_publication(source)
    second = prepare_national_publication(source)

    assert first["asset_id"] == second["asset_id"]
    assert first["stations"] == second["stations"]
    assert len(first["stations"]) == 1
    station = first["stations"][0]
    assert station["basin_id"] == "IRTYSH"
    assert station["water_object_name"] == "Ертис"
    assert station["latitude"] == 52.3
    assert {row["parameter"] for row in first["observations"]} == {
        "water_level", "discharge",
    }
    assert all(row["observation_date"].isoformat() == "2026-10-20" for row in first["observations"])


def test_observation_upsert_refreshes_the_source_publication_date():
    source = inspect.getsource(import_national_publication)

    assert "observation_date=EXCLUDED.observation_date" in source
