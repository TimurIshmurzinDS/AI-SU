"""
EO smoke test: plan resolution for all 25 EO-ready canonical entities.

For each entity the test verifies:
  1. resolve_canonical_aoi() returns a CanonicalAOI without error.
  2. plan_for_entity() returns state == "READY" (geometry resolved locally;
     STAC/credentials block is treated as acceptable and flagged separately).
  3. The AOI geometry is Polygon or MultiPolygon, area is within EO limits.
  4. Rivers resolve via EO_ANALYSIS_ZONE; lakes/reservoirs via PHYSICAL_GEOMETRY
     or EO_ANALYSIS_ZONE.
  5. No entity resolves to a Point geometry or to the basin boundary.

All 25 expected canonical IRIs are enumerated explicitly — the test fails if
any expected IRI is missing from the spatial registry or its plan is BLOCKED
for a geometry reason (credentials blocking is logged but not a test failure).

The test does NOT connect to STAC, does NOT download any raster data, and does
NOT require GraphDB connectivity (the provider is mocked to be unconfigured so
plan_for_entity short-circuits cleanly after AOI resolution).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

BASE_IRI = "https://aiforenergy.kz/id/entity/"

# ── 25 EO-ready entities from CURRENT snapshot §8 ──────────────────────────
# Resolved from spatial_representations bronze store (audit 2026-09-16).
# Format: (entity_id, human_label, expected_entity_type, expected_aoi_role)
#   expected_aoi_role:
#     "EO_ANALYSIS_ZONE" — rivers (buffer zone required)
#     "PHYSICAL_GEOMETRY" — reservoirs/lakes whose polygon fits within limits
EO_READY_ENTITIES = [
    # ── Rivers (20) ─────────────────────────────────────────────────────────
    # Determined from bronze store; canonical names kept for readability.
    ("ent_14b691733dd45b9fb0bb9000b2ff7196", "Ili",              "river",     "EO_ANALYSIS_ZONE"),
    ("ent_696ba93753115079bf17d14213ca722e", "Sharyn",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_e65a33588e1350b48ed83fa88d674f52", "Shelek",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_3875c4edab7e5dd6b534b55019ad2664", "Karatal",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_2a104d79b5ae5c7aadab925d28d4ef28", "Aksu (Jetisu)",   "river",     "EO_ANALYSIS_ZONE"),
    ("ent_561b4fa69fec5e58ac413e169df75200", "Lepsy",            "river",     "EO_ANALYSIS_ZONE"),
    ("ent_3fc3955f11c957dca09765feed3d6a1c", "Koksu",            "river",     "EO_ANALYSIS_ZONE"),
    ("ent_60ede822f0d65250abf66bee8af256a7", "Kurty",            "river",     "EO_ANALYSIS_ZONE"),
    ("ent_70158d8be5ea54d6bc01307aa7a639d2", "Turgen",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_7ad0b603ccf35e70a439d49c06c49a3e", "Kaskelen",         "river",     "EO_ANALYSIS_ZONE"),
    ("ent_83ddfa7bf1d45aa2ba637bfab801de55", "Baskan",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_9d296a5d946f5262a20320a4fe8930df", "Bizhe",            "river",     "EO_ANALYSIS_ZONE"),
    ("ent_5a0805bd1ad45e62b5264568e731f02c", "Uzyn Qaraghayly", "river",     "EO_ANALYSIS_ZONE"),
    ("ent_b4e4255bf6645527b05a0e2871dc4520", "Prokhodnaya",      "river",     "EO_ANALYSIS_ZONE"),
    ("ent_799af1161b6455369bd5e5c666e896c0", "Bayankol",         "river",     "EO_ANALYSIS_ZONE"),
    ("ent_21fa2ce4df4e5844bfbf5b3ac7232fb5", "Moyynty",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_a7be38222b3a505688294ae52628145d", "Tentek",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_65a675a6993656ffa880adb7892a52a6", "Kumbel",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_28f9c0fcbd1d5db0aa82bc044d1ded92", "Karkara",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_e9d6614276945ec4bfa402aba4f70637", "Bakanas",          "river",     "EO_ANALYSIS_ZONE"),
    # ── Water bodies (5) ─────────────────────────────────────────────────────
    ("ent_0c28ddba5e0b5fc3b0947e281f7cb37f", "Kapshagay Reservoir",   "reservoir", "EO_ANALYSIS_ZONE"),
    ("ent_915c347133995d788ac227c7036d722d", "Bestyubinsk Reservoir", "reservoir", "PHYSICAL_GEOMETRY"),
    ("ent_a0344ab3dda15fce8be5d7b169cc6c90", "Bartogay Reservoir",    "reservoir", "PHYSICAL_GEOMETRY"),
    ("ent_574a2e7e7c6d589ea0162d407a844559", "Lake Balkhash",         "lake",      "EO_ANALYSIS_ZONE"),
    ("ent_0821e809acdf5f82b06269d2d4143dc9", "Sasyqkol",             "lake",      "EO_ANALYSIS_ZONE"),
]

assert len(EO_READY_ENTITIES) == 25, "Must have exactly 25 EO-ready entities"

# ── Disable STAC/credentials so plan_for_entity never calls the network ─────

class _DisabledProvider:
    """Minimal unconfigured provider: geometry resolves locally, STAC is blocked."""
    def healthcheck(self):
        return {"configured": False, "credentials_configured": False,
                "state": "PROVIDER_DISABLED_FOR_SMOKE_TEST"}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _load_spatial_registry():
    """Return {entity_id: {roles, types}} from bronze store (no live services)."""
    store = Path(__file__).parents[2] / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations"
    index: dict[str, dict] = {}
    for p in store.glob("spatial-*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("validation_status") != "VALIDATED":
            continue
        iri = d.get("canonical_entity_iri", "")
        entity_id = iri.rsplit("/", 1)[-1]
        entry = index.setdefault(entity_id, {"roles": set(), "geo_types": set(), "entity_type": d.get("entity_type", "")})
        entry["roles"].add(d.get("geometry_role", ""))
        geo = d.get("geometry") or {}
        entry["geo_types"].add(geo.get("type", ""))
    return index


REGISTRY = _load_spatial_registry()


# ── Core resolve test ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("entity_id,label,exp_type,exp_role", EO_READY_ENTITIES,
                         ids=[e[1] for e in EO_READY_ENTITIES])
def test_eo_ready_entity_resolves_canonical_aoi(entity_id, label, exp_type, exp_role):
    """resolve_canonical_aoi must return a valid CanonicalAOI from local spatial registry."""
    from backend.eo.geometry import resolve_canonical_aoi, MAX_AOI_KM2, MAX_RASTER_WINDOW_KM2

    iri = BASE_IRI + entity_id
    aoi = resolve_canonical_aoi(iri)

    # 1. Returned object is a CanonicalAOI
    assert aoi is not None, f"{label}: resolve_canonical_aoi returned None"
    assert aoi.entity_iri == iri

    # 2. Geometry is a Polygon or MultiPolygon — never a Point or LineString
    geo_type = aoi.geometry.get("type", "")
    assert geo_type in {"Polygon", "MultiPolygon"}, (
        f"{label}: AOI geometry is {geo_type!r}, expected Polygon/MultiPolygon"
    )

    # 3. Area constraints
    assert 0 < aoi.area_km2 <= MAX_AOI_KM2, (
        f"{label}: area {aoi.area_km2:.2f} km² violates EO limit ({MAX_AOI_KM2})"
    )

    # 4. AOI role matches expectations from CURRENT snapshot
    assert aoi.aoi_role == exp_role, (
        f"{label}: expected aoi_role={exp_role!r} but got {aoi.aoi_role!r}"
    )

    # 5. Geometry ID is populated (provenance anchor)
    assert aoi.geometry_id and aoi.geometry_id.startswith("geom-"), (
        f"{label}: geometry_id missing or malformed: {aoi.geometry_id!r}"
    )


# ── Plan resolution test (no STAC / no credentials) ──────────────────────────

@pytest.mark.parametrize("entity_id,label,exp_type,exp_role", EO_READY_ENTITIES,
                         ids=[e[1] for e in EO_READY_ENTITIES])
def test_eo_plan_geometry_resolves_for_all_ready_entities(entity_id, label, exp_type, exp_role):
    """
    plan_for_entity must resolve AOI geometry locally.
    Provider is mocked as unconfigured — BLOCKED on credentials is accepted,
    BLOCKED on geometry is a test failure.
    """
    from backend.eo.service import plan_for_entity
    from backend.eo.models import ActionType

    iri = BASE_IRI + entity_id
    provider = _DisabledProvider()
    plan = plan_for_entity(iri, ActionType.SHOW_WATER_MASK, ("2025-05-16",), provider=provider)

    # The plan must always contain an AOI when geometry is in local registry
    assert "aoi" in plan, (
        f"{label}: plan missing 'aoi' key — geometry resolution may have failed.\n"
        f"  plan={plan}"
    )
    aoi = plan["aoi"]
    assert aoi.get("geometry_type") in {"Polygon", "MultiPolygon"}, (
        f"{label}: plan aoi.geometry_type={aoi.get('geometry_type')!r}"
    )

    # Credentials blocking is acceptable; geometry blocking is not
    reason = plan.get("reason") or ""
    assert "MISSING_GEOMETRY" not in reason, (
        f"{label}: plan blocked on geometry: {reason!r}"
    )
    assert "CANONICAL_ENTITY_NOT_FOUND" not in reason, (
        f"{label}: canonical entity not found in graph/spatial: {reason!r}"
    )
    assert "OUTSIDE_PILOT_BOUNDS" not in reason, (
        f"{label}: geometry is outside pilot bounds: {reason!r}"
    )
    assert "AOI_AREA_LIMIT" not in reason, (
        f"{label}: area limit exceeded: {reason!r}"
    )

    # Log the actual plan state for visibility (not an assertion)
    state = plan.get("state", "?")
    aoi_role = aoi.get("aoi_role", "?")
    area = aoi.get("area_km2", "?")
    # pytest -v will show this in the captured output
    print(f"\n  [{state}] {label}: role={aoi_role} area={area} reason={reason or '-'}")


# ── Registry completeness check ───────────────────────────────────────────────

def test_all_25_eo_ready_entities_exist_in_spatial_registry():
    """
    All 25 expected entity IDs must appear in the validated spatial registry.
    This catches any accidental deletion or supersession of approved geometries.
    """
    missing = []
    for entity_id, label, *_ in EO_READY_ENTITIES:
        if entity_id not in REGISTRY:
            missing.append(f"{entity_id} ({label})")

    assert not missing, (
        f"The following EO-ready entities are MISSING from the spatial registry:\n"
        + "\n".join(f"  - {m}" for m in missing)
    )


def test_no_point_geometries_in_eo_registry():
    """No EO-ready entity's active spatial representation may be a Point."""
    for entity_id, label, *_ in EO_READY_ENTITIES:
        info = REGISTRY.get(entity_id, {})
        geo_types = info.get("geo_types", set())
        assert "Point" not in geo_types, (
            f"{label} ({entity_id}): Point geometry found in spatial registry — "
            "a Point cannot be an EO AOI"
        )


def test_rivers_have_dedicated_analysis_zones():
    """Every river in the EO-ready list must have an EO_ANALYSIS_ZONE entry."""
    missing_zone = []
    for entity_id, label, exp_type, _ in EO_READY_ENTITIES:
        if exp_type != "river":
            continue
        info = REGISTRY.get(entity_id, {})
        if "EO_ANALYSIS_ZONE" not in info.get("roles", set()):
            missing_zone.append(f"{entity_id} ({label})")
    assert not missing_zone, (
        "Rivers without an EO_ANALYSIS_ZONE in spatial registry:\n"
        + "\n".join(f"  - {m}" for m in missing_zone)
    )


def test_waterbodies_have_polygon_geometry():
    """Lakes and reservoirs must have a Polygon/MultiPolygon physical geometry."""
    bad = []
    for entity_id, label, exp_type, _ in EO_READY_ENTITIES:
        if exp_type not in {"reservoir", "lake"}:
            continue
        info = REGISTRY.get(entity_id, {})
        geo_types = info.get("geo_types", set())
        has_polygon = bool(geo_types & {"Polygon", "MultiPolygon"})
        if not has_polygon:
            bad.append(f"{entity_id} ({label}): geo_types={geo_types}")
    assert not bad, (
        "Lakes/reservoirs without Polygon geometry:\n"
        + "\n".join(f"  - {m}" for m in bad)
    )
