import pytest

from backend.eo.reference_validation import compare_monthly_reference, validate_reference_document


def observation(identifier, month, value, *, scope="BALKHASH_LAKE", checksum="a" * 64):
    return {
        "observation_id": identifier,
        "canonical_entity_id": "ent_574a2e7e7c6d589ea0162d407a844559",
        "object_scope": scope,
        "month": month,
        "metric": "surface_water_area",
        "value_km2": value,
        "unit": "km2",
        "analysis_geometry_sha256": checksum,
        "method": "official shoreline interpretation",
        "source": {
            "organization": "Ministry test fixture",
            "document_url": "https://example.test/official-series",
            "retrieved_at": "2026-10-21T00:00:00Z",
        },
    }


def test_reference_document_requires_comparable_identity_and_provenance():
    payload = {"schema": "open-water-reference-observations/v1", "observations": [observation("official-1", "2024-01", 11)]}
    assert validate_reference_document(payload)[0]["value_km2"] == 11

    bad = {"schema": payload["schema"], "observations": [{**payload["observations"][0], "unit": "m3"}]}
    with pytest.raises(ValueError, match="REFERENCE_OBSERVATION_INVALID"):
        validate_reference_document(bad)


def test_reference_comparison_uses_only_exact_scope_geometry_and_month_matches():
    monthly = [
        {"month": "2024-01", "area_km2": 10, "area_lower_km2": 9, "area_upper_km2": 12},
        {"month": "2024-02", "area_km2": 15, "area_lower_km2": 13, "area_upper_km2": 17},
    ]
    references = [
        observation("official-1", "2024-01", 11),
        observation("wrong-scope", "2024-02", 14, scope="ILI_DELTA"),
        {**observation("wrong-entity", "2024-02", 14), "canonical_entity_id": "ent_other"},
        observation("wrong-geometry", "2024-02", 14, checksum="b" * 64),
        observation("missing-month", "2024-03", 14),
    ]

    result = compare_monthly_reference(monthly, references, object_scope="BALKHASH_LAKE", geometry_sha256="a" * 64)

    assert result["matched_months"] == 1
    assert result["matches"][0]["within_classification_bounds"] is True
    assert result["summary"]["mean_absolute_error_km2"] == 1
    assert result["summary"]["mean_bias_km2"] == -1
    assert {row["reason"] for row in result["excluded"]} == {
        "OBJECT_SCOPE_MISMATCH", "CANONICAL_ENTITY_MISMATCH", "ANALYSIS_GEOMETRY_MISMATCH", "COMPUTED_MONTH_UNAVAILABLE",
    }
    assert result["scientific_validation"] == "REFERENCE_COMPARISON_ONLY_NOT_INDEPENDENT_VALIDATION"

