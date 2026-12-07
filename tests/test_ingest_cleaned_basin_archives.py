from __future__ import annotations

import pytest

from scripts.ingest_cleaned_basin_archives_20261120 import (
    BOUNDARY_SHA256,
    EXPECTED_COUNTS,
    SCOPE_ID,
    SRC_ANNUAL_NAME,
    SRC_PERSONA_NAME,
    annual_observation_payload,
    classify_annual_conflict,
    persona_climatology_payload,
    persona_period_stat_payload,
    prepare_bundle,
)


def test_prepare_bundle_offline_counts_and_invariants():
    bundle = prepare_bundle()
    assert bundle["counts"] == EXPECTED_COUNTS
    assert len(bundle["annual_docs"]) == 24
    assert len(bundle["decadal_docs"]) == 81
    assert len(bundle["subdaily_docs"]) == 42
    # Ensure zero 2024+ dates in annual SOURCE_ONLY_NUMERIC rows
    years = {int(r["source_year"]) for _, r in bundle["annual_source_only_rows"]}
    assert years == {2001, 2004, 2005, 2008, 2010, 2011}


def test_annual_observation_payload_rejects_non_source_only_and_2024_plus():
    hydro_params = {"discharge": "par_q", "water_level": "par_h"}
    row = {
        "comparison": "SOURCE_ONLY_NUMERIC",
        "parameter": "discharge",
        "unit": "m3/s",
        "value": 42.5,
        "raw_value": "42.5",
        "date": "2011-05-10",
        "station_code": "14257",
        "canonical_entity_id": "ent_station_1",
        "source_url": "https://www.kazhydromet.kz/test.pdf",
        "source_year": 2011,
        "source_page": 15,
        "source_sha256": "abc123",
        "candidate_id": "cand_1",
        "flags": [],
    }
    payload, proof = annual_observation_payload(row, hydro_params, "v3")
    assert payload["domain"] == "hydrology"
    assert payload["value_numeric"] == 42.5
    assert payload["canonical_metadata"]["source_name"] == SRC_ANNUAL_NAME
    assert payload["canonical_metadata"]["scope_id"] == SCOPE_ID
    assert payload["canonical_metadata"]["boundary_sha256"] == BOUNDARY_SHA256
    assert proof["canonical_fact_id"] == payload["canonical_fact_id"]

    with pytest.raises(ValueError, match="Only SOURCE_ONLY_NUMERIC"):
        annual_observation_payload({**row, "comparison": "NUMERIC_DIFFERS"}, hydro_params, "v3")

    with pytest.raises(ValueError, match="Unexpected 2024\\+"):
        annual_observation_payload({**row, "date": "2024-01-05", "source_year": 2024}, hydro_params, "v3")


def test_persona_period_stat_preserves_missing_without_zero_imputation():
    period_params = {"precipitation_day_sum": "par_p_day"}
    missing_row = {
        "key": "deadbeef" * 8,
        "table_id": "07",
        "station_id": "4317700",
        "entity_id": "ent_kazhydromet_meteo_4317700",
        "parameter_id": "precipitation_day_sum",
        "unit": "mm",
        "missing": True,
        "value_numeric": None,
        "raw_value": "-",
        "aggregation_period": "calendar_period",
        "period": {
            "temporal_grain": "calendar_month",
            "period_start": "2023-04-01",
            "period_end": "2023-04-30",
            "period_basis": "EXACT_SOURCE_REQUEST_CONTROLS",
        },
        "source_sha256": "f00d" * 16,
        "source_path": "output/test.json",
        "row_index": 0,
        "column_index": 2,
    }
    payload, _ = persona_period_stat_payload(missing_row, period_params)
    assert payload["domain"] == "meteorology_period_statistics"
    assert payload["observation_date"] is None
    assert payload["value_numeric"] is None
    assert payload["canonical_metadata"]["source_missing"] is True
    assert payload["canonical_metadata"]["source_name"] == SRC_PERSONA_NAME


def test_classify_annual_conflict_root_causes():
    assert classify_annual_conflict({"comparison": "SOURCE_UNPARSED_REQUIRES_REVIEW", "source_year": 2010, "station_code": "14002"}) == "SOURCE_UNPARSED_TOKEN_PRESERVED"
    assert classify_annual_conflict({"comparison": "NUMERIC_DIFFERS", "source_year": 2024, "station_code": "14005"}) == "PUBLISHED_2024_RECALCULATION_OR_INTERPOLATION"
    assert classify_annual_conflict({"comparison": "NUMERIC_DIFFERS", "source_year": 2018, "station_code": "14257"}) == "UPSTREAM_ECODATA_COLUMN_OR_ROW_SHIFT"
    assert classify_annual_conflict({"comparison": "NUMERIC_DIFFERS", "source_year": 2023, "station_code": "14369"}) == "STATION_14369_DEC2023_STEP_DIFFERENCE"
    assert classify_annual_conflict({"comparison": "NUMERIC_DIFFERS", "source_year": 2021, "station_code": "14254"}) == "UPSTREAM_ECODATA_SCALING_OR_COLON_PARSE_ERROR"
