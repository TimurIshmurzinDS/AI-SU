"""
EO smoke / regression contract: all 25 EO-ready canonical entities.

Design constraints
──────────────────
* Completely offline — no STAC, no S3, no raster, no GraphDB.
* Registry loader raises on parse errors (no silent continue).
* Only VALIDATED (= active) representations are considered.
  SUPERSEDED entries are skipped explicitly, not by a bare except.
* Indexed structure: entity → {role → {spatial_id, geo_type, ...}}
  so role ↔ geometry_type pairs are never mixed across roles.
* Duplicate ACTIVE invariant: (iri, role, source_dataset) → exactly one.
* plan_for_entity: only EO_PROVIDER_DISABLED is an acceptable block reason;
  any other reason is a test failure.
* REPRESENTATIVE_POINT is a valid spatial role but must never appear as
  an EO AOI — checked on the resolver output, not on the raw registry.
* List of 25 entities is explicit and regression-locked.

Spatial JSON schema (confirmed from bronze store 2026-09-16)
─────────────────────────────────────────────────────────────
Required fields present in every VALIDATED document:
  spatial_id, canonical_entity_iri, entity_type, geometry_role,
  geometry_type, geometry{type}, source_asset_id, source_dataset,
  source_feature_id, validation_status, checksum, source_checksum,
  published_at, mapping_method, identity_basis, reviewer.

Optional / derived-only:
  derived_from_spatial_id, derivation_method, buffer_m,
  segment_radius_m, radius_m, interpretation.

SUPERSEDED-only extra field:
  superseded_by_spatial_id.

Geometry role ↔ geometry_type constraints
─────────────────────────────────────────
PHYSICAL_GEOMETRY:
  river      → LineString | MultiLineString
  lake       → Polygon | MultiPolygon
  reservoir  → Polygon | MultiPolygon

EO_ANALYSIS_ZONE:
  river      → Polygon | MultiPolygon   (buffered corridor)
  lake       → Polygon | MultiPolygon   (sampling zone)
  reservoir  → Polygon | MultiPolygon   (sampling zone)
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest

# ── Paths ─────────────────────────────────────────────────────────────────────
_STORE = (
    Path(__file__).parents[2]
    / "AI-For-Energy-parser"
    / "storage"
    / "bronze"
    / "spatial_representations"
)

BASE_IRI = "https://aiforenergy.kz/id/entity/"

# ── EO-ready canonical entities (explicit regression contract) ─────────────
# Format: (entity_id, human_label, expected_entity_type, expected_aoi_role)
# expected_aoi_role = role resolve_canonical_aoi() MUST return.
EO_READY_ENTITIES: list[tuple[str, str, str, str]] = [
    # ── Rivers (20) ───────────────────────────────────────────────────────────
    ("ent_14b691733dd45b9fb0bb9000b2ff7196", "Ili",             "river",     "EO_ANALYSIS_ZONE"),
    ("ent_696ba93753115079bf17d14213ca722e", "Sharyn",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_e65a33588e1350b48ed83fa88d674f52", "Shelek",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_3875c4edab7e5dd6b534b55019ad2664", "Karatal",         "river",     "EO_ANALYSIS_ZONE"),
    ("ent_2a104d79b5ae5c7aadab925d28d4ef28", "Aksu (Jetisu)",   "river",     "EO_ANALYSIS_ZONE"),
    ("ent_561b4fa69fec5e58ac413e169df75200", "Lepsy",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_3fc3955f11c957dca09765feed3d6a1c", "Koksu",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_60ede822f0d65250abf66bee8af256a7", "Kurty",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_70158d8be5ea54d6bc01307aa7a639d2", "Turgen",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_7ad0b603ccf35e70a439d49c06c49a3e", "Kaskelen",        "river",     "EO_ANALYSIS_ZONE"),
    ("ent_83ddfa7bf1d45aa2ba637bfab801de55", "Baskan",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_9d296a5d946f5262a20320a4fe8930df", "Bizhe",           "river",     "EO_ANALYSIS_ZONE"),
    ("ent_5a0805bd1ad45e62b5264568e731f02c", "Uzyn Qaraghayly", "river",     "EO_ANALYSIS_ZONE"),
    ("ent_b4e4255bf6645527b05a0e2871dc4520", "Prokhodnaya",     "river",     "EO_ANALYSIS_ZONE"),
    ("ent_799af1161b6455369bd5e5c666e896c0", "Bayankol",        "river",     "EO_ANALYSIS_ZONE"),
    ("ent_21fa2ce4df4e5844bfbf5b3ac7232fb5", "Moyynty",         "river",     "EO_ANALYSIS_ZONE"),
    ("ent_a7be38222b3a505688294ae52628145d", "Tentek",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_65a675a6993656ffa880adb7892a52a6", "Kumbel",          "river",     "EO_ANALYSIS_ZONE"),
    ("ent_28f9c0fcbd1d5db0aa82bc044d1ded92", "Karkara",         "river",     "EO_ANALYSIS_ZONE"),
    ("ent_e9d6614276945ec4bfa402aba4f70637", "Bakanas",         "river",     "EO_ANALYSIS_ZONE"),
    # ── Water bodies (5) ──────────────────────────────────────────────────────
    # Kapshagay: EO_ANALYSIS_ZONE because physical extent > raster window limit.
    ("ent_0c28ddba5e0b5fc3b0947e281f7cb37f", "Kapshagay Reservoir",   "reservoir", "EO_ANALYSIS_ZONE"),
    # Bestyubinsk/Bartogay: small enough → PHYSICAL_GEOMETRY used directly.
    ("ent_915c347133995d788ac227c7036d722d", "Bestyubinsk Reservoir", "reservoir", "PHYSICAL_GEOMETRY"),
    ("ent_a0344ab3dda15fce8be5d7b169cc6c90", "Bartogay Reservoir",    "reservoir", "PHYSICAL_GEOMETRY"),
    ("ent_574a2e7e7c6d589ea0162d407a844559", "Lake Balkhash",         "lake",      "EO_ANALYSIS_ZONE"),
    ("ent_0821e809acdf5f82b06269d2d4143dc9", "Sasyqkol",              "lake",      "EO_ANALYSIS_ZONE"),
]
assert len(EO_READY_ENTITIES) == 25, "Regression contract requires exactly 25 EO-ready entities"

# ── Allowed geometry types per (entity_type, geometry_role) ──────────────────
_ALLOWED_GEO_TYPES: dict[tuple[str, str], frozenset[str]] = {
    ("river",     "PHYSICAL_GEOMETRY"): frozenset({"LineString", "MultiLineString"}),
    ("river",     "EO_ANALYSIS_ZONE"):  frozenset({"Polygon", "MultiPolygon"}),
    ("lake",      "PHYSICAL_GEOMETRY"): frozenset({"Polygon", "MultiPolygon"}),
    ("lake",      "EO_ANALYSIS_ZONE"):  frozenset({"Polygon", "MultiPolygon"}),
    ("reservoir", "PHYSICAL_GEOMETRY"): frozenset({"Polygon", "MultiPolygon"}),
    ("reservoir", "EO_ANALYSIS_ZONE"):  frozenset({"Polygon", "MultiPolygon"}),
}

# Required fields that must be non-empty in every VALIDATED document.
_REQUIRED_STR_FIELDS = (
    "spatial_id", "canonical_entity_iri", "entity_type", "geometry_role",
    "geometry_type", "source_asset_id", "source_dataset", "source_feature_id",
    "validation_status", "checksum", "source_checksum", "published_at",
    "mapping_method", "identity_basis", "reviewer",
)


# ── Registry loader ───────────────────────────────────────────────────────────

def _load_registry(store: Path = _STORE) -> dict[str, dict[str, list[dict]]]:
    """
    Load VALIDATED (active) spatial representations from disk.

    Returns
    -------
    {entity_id: {geometry_role: [doc, ...]}}

    Parse errors raise immediately with the offending filename — no silent skip.
    SUPERSEDED entries are explicitly skipped.
    """
    index: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for path in sorted(store.glob("spatial-*.json")):
        raw = path.read_text(encoding="utf-8")           # OSError → fail loud
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AssertionError(
                f"Corrupt spatial JSON: {path.name}\n  {exc}"
            ) from exc

        status = doc.get("validation_status")
        if status == "SUPERSEDED":
            continue                                      # historical — skip
        if status != "VALIDATED":
            raise AssertionError(
                f"Unexpected validation_status={status!r} in {path.name}"
            )

        # Check required fields
        missing_fields = [f for f in _REQUIRED_STR_FIELDS if not doc.get(f)]
        if missing_fields:
            raise AssertionError(
                f"Missing required fields {missing_fields} in {path.name}"
            )

        iri = doc["canonical_entity_iri"]
        entity_id = iri.rsplit("/", 1)[-1]
        role = doc["geometry_role"]
        index[entity_id][role].append(doc)

    return index


# Module-level load — fails immediately if any JSON is corrupt.
REGISTRY: dict[str, dict[str, list[dict]]] = _load_registry()


# ── Mock provider ─────────────────────────────────────────────────────────────

class _DisabledProvider:
    """Unconfigured provider: AOI resolves locally; STAC is blocked."""
    def healthcheck(self) -> dict:
        return {
            "configured": False,
            "credentials_configured": False,
            "state": "PROVIDER_DISABLED_FOR_SMOKE_TEST",
        }


_PROVIDER = _DisabledProvider()
_GEOMETRY_BLOCK_REASONS = frozenset({
    "MISSING_GEOMETRY",
    "MISSING_ANALYSIS_ZONE",
    "CANONICAL_ENTITY_NOT_FOUND",
    "CANONICAL_RESERVOIR_REQUIRED",
    "OUTSIDE_PILOT_BOUNDS",
    "AOI_AREA_LIMIT",
    "AOI_RASTER_WINDOW_LIMIT",
    "INVALID_CANONICAL_ENTITY",
    "GEOMETRY_CHECKSUM_MISMATCH",
    "GEOMETRY_SOURCE_CHECKSUM_MISMATCH",
    "GRAPH_UNAVAILABLE",
})


# ═══════════════════════════════════════════════════════════════════════════════
# 1.  resolve_canonical_aoi — per-entity AOI contract
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "entity_id,label,exp_type,exp_role",
    EO_READY_ENTITIES,
    ids=[e[1] for e in EO_READY_ENTITIES],
)
def test_eo_aoi_resolves_to_polygon_with_correct_role(
    entity_id: str, label: str, exp_type: str, exp_role: str
) -> None:
    """
    resolve_canonical_aoi() must return a valid CanonicalAOI:
    - entity_iri matches the requested IRI
    - geometry is Polygon or MultiPolygon (never Point / LineString)
    - aoi_role matches expected role from the regression contract
    - area_km2 is positive and within EO limits
    - geometry_id is a non-empty provenance anchor
    - provenance string is non-empty
    """
    from backend.eo.geometry import MAX_AOI_KM2, resolve_canonical_aoi

    iri = BASE_IRI + entity_id
    aoi = resolve_canonical_aoi(iri)

    assert aoi is not None, f"{label}: resolve_canonical_aoi returned None"
    assert aoi.entity_iri == iri, (
        f"{label}: aoi.entity_iri mismatch — got {aoi.entity_iri!r}"
    )

    # Geometry type: AOI must always be a polygon — never Point or LineString
    geo_type = aoi.geometry.get("type", "")
    assert geo_type in {"Polygon", "MultiPolygon"}, (
        f"{label}: AOI geometry_type={geo_type!r}; "
        "Point and LineString are forbidden as EO AOI"
    )

    # AOI role must match regression contract exactly
    assert aoi.aoi_role == exp_role, (
        f"{label}: expected aoi_role={exp_role!r}, got {aoi.aoi_role!r}"
    )

    # Area constraints
    assert 0 < aoi.area_km2 <= MAX_AOI_KM2, (
        f"{label}: area_km2={aoi.area_km2:.4f} violates (0, {MAX_AOI_KM2}] limit"
    )

    # Provenance anchor
    assert aoi.geometry_id and aoi.geometry_id.startswith("geom-"), (
        f"{label}: geometry_id malformed: {aoi.geometry_id!r}"
    )
    assert aoi.provenance, f"{label}: provenance is empty"


# ═══════════════════════════════════════════════════════════════════════════════
# 2.  plan_for_entity — strict reason check
# ═══════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "entity_id,label,exp_type,exp_role",
    EO_READY_ENTITIES,
    ids=[e[1] for e in EO_READY_ENTITIES],
)
def test_eo_plan_blocked_only_on_provider_not_geometry(
    entity_id: str, label: str, exp_type: str, exp_role: str
) -> None:
    """
    plan_for_entity() with a disabled provider must:
    - include 'aoi' with Polygon/MultiPolygon geometry
    - be BLOCKED for reason=EO_PROVIDER_DISABLED only
    Any geometry-related block reason is a test failure.
    Any unexpected block reason is also a test failure.
    """
    from backend.eo.models import ActionType
    from backend.eo.service import plan_for_entity

    iri = BASE_IRI + entity_id
    plan = plan_for_entity(iri, ActionType.SHOW_WATER_MASK, ("2025-05-16",), provider=_PROVIDER)

    # AOI must be present (geometry resolved from local registry)
    assert "aoi" in plan, (
        f"{label}: plan missing 'aoi' — geometry resolution failed.\n  plan={plan}"
    )
    aoi = plan["aoi"]
    geo_type = aoi.get("geometry_type", "")
    assert geo_type in {"Polygon", "MultiPolygon"}, (
        f"{label}: plan aoi.geometry_type={geo_type!r}, expected Polygon/MultiPolygon"
    )

    # AOI role echoed into plan must match contract
    assert aoi.get("aoi_role") == exp_role, (
        f"{label}: plan aoi.aoi_role={aoi.get('aoi_role')!r}, expected {exp_role!r}"
    )

    # Reason must be exactly EO_PROVIDER_DISABLED — nothing else
    reason = plan.get("reason") or ""
    if reason:
        assert reason == "EO_PROVIDER_DISABLED", (
            f"{label}: unexpected block reason {reason!r}.\n"
            f"  If this is a geometry error, fix the registry. "
            f"  If it is a new valid reason, update the test explicitly.\n"
            f"  Full plan: {plan}"
        )
    # If reason is empty the plan is READY (provider online), which is also fine.

    # Print one-liner for -s visibility
    state = plan.get("state", "?")
    area = aoi.get("area_km2", "?")
    print(f"\n  [{state}] {label}: role={exp_role} area={area} reason={reason or '-'}")


# ═══════════════════════════════════════════════════════════════════════════════
# 3.  Registry invariants (no live services)
# ═══════════════════════════════════════════════════════════════════════════════

def test_all_25_entities_present_in_registry() -> None:
    """All 25 IDs must exist in VALIDATED registry. Any removal is a regression."""
    missing = [
        f"{eid} ({lbl})"
        for eid, lbl, *_ in EO_READY_ENTITIES
        if eid not in REGISTRY
    ]
    assert not missing, (
        "EO-ready entities MISSING from spatial registry:\n"
        + "\n".join(f"  - {m}" for m in missing)
    )


def test_no_duplicate_active_representations() -> None:
    """
    Invariant: (canonical_entity_iri, geometry_role, source_dataset) →
    at most ONE VALIDATED representation.
    """
    store = _STORE
    # bucket: key → list of spatial_ids
    bucket: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for path in sorted(store.glob("spatial-*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("validation_status") != "VALIDATED":
            continue
        key = (
            doc.get("canonical_entity_iri", "?"),
            doc.get("geometry_role", "?"),
            doc.get("source_dataset", "?"),
        )
        bucket[key].append(doc.get("spatial_id", path.name))

    duplicates = {k: v for k, v in bucket.items() if len(v) > 1}
    assert not duplicates, (
        "Duplicate ACTIVE representations found:\n"
        + "\n".join(
            f"  iri={k[0].rsplit('/',1)[-1]} role={k[1]} dataset={k[2]!r}: {v}"
            for k, v in duplicates.items()
        )
    )


def test_entity_type_matches_contract_in_registry() -> None:
    """
    entity_type stored in VALIDATED spatial JSON must match the regression
    contract for all 25 EO-ready entities.
    """
    mismatches = []
    for entity_id, label, exp_type, _ in EO_READY_ENTITIES:
        roles = REGISTRY.get(entity_id)
        if not roles:
            continue  # covered by test_all_25_entities_present_in_registry
        for role, docs in roles.items():
            for doc in docs:
                actual_type = doc.get("entity_type", "")
                if actual_type != exp_type:
                    mismatches.append(
                        f"{label} ({entity_id}) role={role}: "
                        f"expected entity_type={exp_type!r}, "
                        f"got {actual_type!r} in {doc['spatial_id']}"
                    )
    assert not mismatches, (
        "entity_type mismatches in spatial registry:\n"
        + "\n".join(f"  - {m}" for m in mismatches)
    )


def test_geometry_role_matches_geometry_type_for_all_active_representations() -> None:
    """
    For every VALIDATED representation of the 25 EO-ready entities, verify:
      river  + PHYSICAL_GEOMETRY → LineString | MultiLineString
      river  + EO_ANALYSIS_ZONE  → Polygon | MultiPolygon
      lake/reservoir + any role  → Polygon | MultiPolygon
    """
    violations = []
    for entity_id, label, exp_type, _ in EO_READY_ENTITIES:
        for role, docs in REGISTRY.get(entity_id, {}).items():
            allowed = _ALLOWED_GEO_TYPES.get((exp_type, role))
            if allowed is None:
                continue  # role not covered by contract — skip silently
            for doc in docs:
                actual = doc.get("geometry_type", "")
                if actual not in allowed:
                    violations.append(
                        f"{label} ({entity_id}) "
                        f"role={role} entity_type={exp_type}: "
                        f"geometry_type={actual!r} not in {set(allowed)}\n"
                        f"  spatial_id={doc['spatial_id']}"
                    )
    assert not violations, (
        "geometry_role ↔ geometry_type violations:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )


def test_rivers_have_eo_analysis_zone_in_registry() -> None:
    """Every river must have an active EO_ANALYSIS_ZONE (Polygon/MultiPolygon)."""
    missing = []
    for entity_id, label, exp_type, _ in EO_READY_ENTITIES:
        if exp_type != "river":
            continue
        zone_docs = REGISTRY.get(entity_id, {}).get("EO_ANALYSIS_ZONE", [])
        if not zone_docs:
            missing.append(f"{entity_id} ({label})")
        else:
            # Also assert the zone is actually a polygon
            for doc in zone_docs:
                gt = doc.get("geometry_type", "")
                if gt not in {"Polygon", "MultiPolygon"}:
                    missing.append(
                        f"{entity_id} ({label}): "
                        f"EO_ANALYSIS_ZONE has geometry_type={gt!r}, expected polygon"
                    )
    assert not missing, (
        "Rivers missing valid EO_ANALYSIS_ZONE:\n"
        + "\n".join(f"  - {m}" for m in missing)
    )


def test_waterbodies_have_polygon_physical_geometry_in_registry() -> None:
    """Lakes and reservoirs must have PHYSICAL_GEOMETRY = Polygon/MultiPolygon."""
    bad = []
    for entity_id, label, exp_type, _ in EO_READY_ENTITIES:
        if exp_type not in {"reservoir", "lake"}:
            continue
        phys_docs = REGISTRY.get(entity_id, {}).get("PHYSICAL_GEOMETRY", [])
        if not phys_docs:
            bad.append(f"{entity_id} ({label}): no PHYSICAL_GEOMETRY entry")
        else:
            for doc in phys_docs:
                gt = doc.get("geometry_type", "")
                if gt not in {"Polygon", "MultiPolygon"}:
                    bad.append(
                        f"{entity_id} ({label}): "
                        f"PHYSICAL_GEOMETRY has geometry_type={gt!r}"
                    )
    assert not bad, (
        "Lakes/reservoirs with bad or missing PHYSICAL_GEOMETRY:\n"
        + "\n".join(f"  - {m}" for m in bad)
    )


def test_aoi_resolver_never_returns_point_for_any_eo_ready_entity() -> None:
    """
    resolve_canonical_aoi() must NEVER return a Point geometry.
    REPRESENTATIVE_POINT is a valid spatial role, but the resolver must not
    use it as an EO AOI fallback.
    """
    from backend.eo.geometry import resolve_canonical_aoi

    point_violations = []
    for entity_id, label, *_ in EO_READY_ENTITIES:
        iri = BASE_IRI + entity_id
        try:
            aoi = resolve_canonical_aoi(iri)
        except (ValueError, RuntimeError) as exc:
            point_violations.append(f"{label}: unexpected error — {exc}")
            continue
        geo_type = aoi.geometry.get("type", "") if aoi else "None"
        if geo_type == "Point":
            point_violations.append(
                f"{label} ({entity_id}): resolver returned Point geometry — "
                "this is a fallback guard violation"
            )
    assert not point_violations, "\n".join(f"  - {v}" for v in point_violations)


def test_provenance_anchor_fields_are_present_in_all_active_representations() -> None:
    """
    Every VALIDATED representation of the 25 EO-ready entities must have
    all required provenance-anchor fields populated and non-empty.
    """
    violations = []
    for entity_id, label, *_ in EO_READY_ENTITIES:
        for role, docs in REGISTRY.get(entity_id, {}).items():
            for doc in docs:
                sid = doc.get("spatial_id", "?")
                for field in _REQUIRED_STR_FIELDS:
                    if not doc.get(field):
                        violations.append(
                            f"{label} ({entity_id}) role={role} "
                            f"spatial_id={sid}: missing field {field!r}"
                        )
    assert not violations, (
        "Missing provenance-anchor fields:\n"
        + "\n".join(f"  - {v}" for v in violations)
    )
