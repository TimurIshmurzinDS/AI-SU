import json
from pathlib import Path
from types import SimpleNamespace

from src.scope.hydro_scope import (
    BASIN_IDS,
    entity_scope_memberships,
    is_kazakhstan_hydropower_row,
    load_scope_config,
)


ROOT = Path(__file__).resolve().parents[1]

EXPECTED_BASINS = {
    "ARAL_SYRDARYA",
    "BALKHASH_ALAKOL",
    "IRTYSH",
    "ISHIM",
    "NURA_SARYSU",
    "TOBOL_TORGAI",
    "ZHAYIK_CASPIAN",
    "SHU_TALAS",
}


def hydropower_row(*, country="Kazakhstan", type_="hydropower", region="Abay Region"):
    return {
        "Country/area": country,
        "Type": type_,
        "Subnational unit (state, province)": region,
    }


def test_national_scope_loads_exactly_eight_stable_basin_ids():
    config = load_scope_config(ROOT / "config" / "kazakhstan_hydro_scope.json")

    assert BASIN_IDS == frozenset(EXPECTED_BASINS)
    assert set(config["basin_ids"]) == EXPECTED_BASINS
    assert config["country_code"] == "KZ"


def test_national_hydropower_filter_is_not_limited_to_legacy_regions():
    assert is_kazakhstan_hydropower_row(hydropower_row(region="East Kazakhstan Region"))
    assert is_kazakhstan_hydropower_row(hydropower_row(region="Mangystau Region"))
    assert not is_kazakhstan_hydropower_row(hydropower_row(country="Kyrgyzstan"))
    assert not is_kazakhstan_hydropower_row(hydropower_row(type_="wind"))


def test_same_name_rivers_keep_distinct_basin_memberships():
    irtysh = SimpleNamespace(
        canonical_name="Aksu River",
        region="Pavlodar Region",
        metadata={"country_code": "KZ", "basin_id": "IRTYSH"},
    )
    balkhash = SimpleNamespace(
        canonical_name="Aksu River",
        region="Jetisu Region",
        metadata={"country": "Kazakhstan", "basin_ids": ["BALKHASH_ALAKOL"]},
    )

    assert entity_scope_memberships(irtysh) == {"COUNTRY:KZ", "BASIN:IRTYSH"}
    assert entity_scope_memberships(balkhash) == {
        "COUNTRY:KZ",
        "BASIN:BALKHASH_ALAKOL",
    }


def test_basin_aliases_normalize_without_merging_unrelated_entities():
    entity = SimpleNamespace(canonical_name="Test River", region=None, metadata={})

    memberships = entity_scope_memberships(
        entity,
        related_basins={"Урало-Каспийский", "Іле-Балқаш"},
    )

    assert memberships == {
        "BASIN:ZHAYIK_CASPIAN",
        "BASIN:BALKHASH_ALAKOL",
    }


def test_boundary_sources_are_registered_with_safe_acquisition_policies():
    registry = json.loads((ROOT / "src" / "sources" / "registry.json").read_text(encoding="utf-8"))
    sources = {item["source_id"]: item for item in registry}

    assert sources["mwri_basin_boundaries_1_od"]["base_url"].startswith("https://www.gov.kz/")
    assert sources["mwri_basin_boundaries_1_od"]["enabled"] is True
    assert sources["nsdi_kazakhstan_boundaries"]["automation_policy"] == (
        "LOCAL_EXPORT_OR_PUBLIC_DOWNLOAD"
    )
    assert sources["nsdi_kazakhstan_boundaries"]["enabled"] is False
