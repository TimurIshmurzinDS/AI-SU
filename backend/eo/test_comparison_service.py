from __future__ import annotations

from datetime import UTC, datetime, timedelta

from backend.eo import comparison_service as service


BASE = datetime(2026, 5, 1, 12, tzinfo=UTC)


def product(index: int, *, valid=0.9):
    return {
        "product_id": f"sat_{index:024d}",
        "acquisition_datetime": (BASE + timedelta(days=index)).isoformat(),
        "entity": {"entity_id": "ent_reservoir", "canonical_name": "Reservoir"},
        "quality": {
            "processing": "USABLE",
            "scientific_validation": "VALIDATED_INDEPENDENT_REFERENCE",
            "valid_pixel_fraction": valid,
        },
        "roles": {
            "surface_area_observation": {
                "metric": "surface_water_area",
                "value": 100.0 + index * 10,
                "unit": "km2",
            }
        },
        "artifact": {"artifact_id": f"eo-{index}"},
    }


def hydro(index: int, *, station=None, relation="SAME_ENTITY"):
    return {
        "evidence_id": f"hydro-{index}",
        "entity_id": station or "ent_reservoir",
        "station_entity_id": station,
        "station_name": "Gauge A" if station else None,
        "observed_at": (BASE + timedelta(days=index, hours=4)).isoformat(),
        "parameter": "water_level",
        "value": 200.0 + index * 5,
        "unit": "cm",
        "relation_status": relation,
        "relation_evidence_type": "DIRECT",
    }


def test_same_entity_temporal_join_and_correlation_are_non_causal(monkeypatch):
    products = [product(index) for index in range(4)]
    monkeypatch.setattr(service, "satellite_product", lambda _id: products[0])
    monkeypatch.setattr(service, "satellite_product_catalog", lambda **_kwargs: {"items": products})
    monkeypatch.setattr(service, "_hydrology_rows", lambda *_args, **_kwargs: [hydro(index) for index in range(4)])

    result = service.compare_satellite_product(products[0]["product_id"])

    assert result["evidence_state"] == "COMPLETED"
    assert result["sample_size"] == 4
    assert result["association"]["pearson"] == 1.0
    assert result["join"]["type"] == "SAME_CANONICAL_ENTITY"
    assert "does not establish causality" in result["caveat"]
    assert "causes" not in result["summary"].lower()


def test_proven_station_join_retains_identity_and_evidence(monkeypatch):
    products = [product(index) for index in range(3)]
    monkeypatch.setattr(service, "satellite_product", lambda _id: products[0])
    monkeypatch.setattr(service, "satellite_product_catalog", lambda **_kwargs: {"items": products})
    monkeypatch.setattr(
        service,
        "_hydrology_rows",
        lambda *_args, **_kwargs: [
            hydro(index, station="ent_station", relation="VALIDATED_HYDROLOGICAL_LINK")
            for index in range(3)
        ],
    )

    result = service.compare_satellite_product(products[0]["product_id"])

    assert result["join"]["type"] == "PROVEN_STATION_RELATION"
    assert result["join"]["station_entity_id"] == "ent_station"
    assert result["join"]["station_name"] == "Gauge A"
    assert result["join"]["evidence_type"] == "DIRECT"


def test_tolerance_low_coverage_and_insufficient_samples_are_explicit(monkeypatch):
    products = [product(0), product(1, valid=0.2), product(2)]
    far = hydro(0)
    far["observed_at"] = (BASE + timedelta(days=20)).isoformat()
    monkeypatch.setattr(service, "satellite_product", lambda _id: products[0])
    monkeypatch.setattr(service, "satellite_product_catalog", lambda **_kwargs: {"items": products})
    monkeypatch.setattr(service, "_hydrology_rows", lambda *_args, **_kwargs: [far])

    result = service.compare_satellite_product(products[0]["product_id"], tolerance_hours=24)

    assert result["evidence_state"] == "INSUFFICIENT_SAMPLE"
    assert "LOW_VALID_PIXEL_COVERAGE" in {item["reason"] for item in result["exclusions"]}
    assert "OUTSIDE_TOLERANCE_WINDOW" in {item["reason"] for item in result["exclusions"]}
    assert result["association"] is None


def test_unproven_station_relation_is_not_joined(monkeypatch):
    products = [product(index) for index in range(3)]
    monkeypatch.setattr(service, "satellite_product", lambda _id: products[0])
    monkeypatch.setattr(service, "satellite_product_catalog", lambda **_kwargs: {"items": products})
    monkeypatch.setattr(
        service,
        "_hydrology_rows",
        lambda *_args, **_kwargs: [hydro(index, station="ent_station", relation="SAME_RIVER_ONLY") for index in range(3)],
    )

    result = service.compare_satellite_product(products[0]["product_id"])

    assert result["evidence_state"] == "INSUFFICIENT_LINKAGE"
    assert result["pairs"] == []


def test_comparison_route_is_registered():
    from pathlib import Path

    routes = Path("backend/eo/routes.py").read_text(encoding="utf-8")
    assert '"/products/{product_id}/comparison"' in routes
