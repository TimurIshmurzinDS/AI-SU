from types import SimpleNamespace

from src.scope.hydro_scope import (
    TARGET_JAMBYL_DISTRICTS,
    is_target_hydropower_row,
    normalize_jambyl_district,
)
from src.scope.hydro_scope_cleanup import (
    compute_visible_entity_ids,
)


def row(
    *,
    region,
    country="Kazakhstan",
    type_="hydropower",
    district="",
    river="Test River",
):
    return {
        "Country/area":
            country,
        "Type":
            type_,
        "Plant / Project name":
            "Test HPP",
        "Subnational unit (state, province)":
            region,
        "Major area (prefecture, district)":
            district,
        "Local area (taluk, county)":
            "",
        "City":
            "",
        "River / Watercourse (hydropower only)":
            river,
    }


def test_exact_kz_basin_regions():
    assert is_target_hydropower_row(
        row(region="Almaty Region")
    )
    assert is_target_hydropower_row(
        row(region="Jetisu Region")
    )
    assert not is_target_hydropower_row(
        row(region="Abay Region")
    )
    assert not is_target_hydropower_row(
        row(
            region="Almaty Region",
            country="China",
        )
    )


def test_jambyl_only_three_districts():
    assert is_target_hydropower_row(
        row(
            region="Jambyl Region",
            district="Moiynkum District",
        )
    )
    assert is_target_hydropower_row(
        row(
            region="Jambyl Region",
            district="Korday District",
        )
    )
    assert is_target_hydropower_row(
        row(
            region="Jambyl Region",
            district="Shu District",
        )
    )
    assert not is_target_hydropower_row(
        row(
            region="Jambyl Region",
            district="Taraz",
        )
    )


def test_jambyl_aliases():
    assert (
        normalize_jambyl_district(
            "Кордайский район"
        )
        == "Korday District"
    )
    assert (
        normalize_jambyl_district(
            "Шуский район"
        )
        == "Shu District"
    )
    assert (
        normalize_jambyl_district(
            "Моинкумский район"
        )
        == "Moiynkum District"
    )


def test_no_non_hydro():
    assert not is_target_hydropower_row(
        row(
            region="Almaty Region",
            type_="oil/gas",
        )
    )


def test_scope_uses_explicit_source_or_topology_not_region_only():
    curated_lake = SimpleNamespace(
        entity_id="lake",
        entity_type="lake",
        canonical_name="Lake Balkhash",
        metadata={
            "source_name": "ili-balkhash-hydrography-v14.5q",
            "source_backed": True,
        },
    )
    curated_station = SimpleNamespace(
        entity_id="station",
        entity_type="hydrological_station",
        canonical_name="Иле - аул Жидели",
        metadata={"source_type": "hydroposts-ibb"},
    )
    region_only_hpp = SimpleNamespace(
        entity_id="region-hpp",
        entity_type="hydropower_plant",
        canonical_name="Region-only HPP",
        metadata={"region": "Almaty Region"},
    )
    entities = {
        item.entity_id: item
        for item in (curated_lake, curated_station, region_only_hpp)
    }

    visible = compute_visible_entity_ids(entities, [])

    assert "lake" in visible
    assert "station" in visible
    assert "region-hpp" not in visible


def test_reference_only_entity_never_enters_application_scope():
    reference_lake = SimpleNamespace(
        entity_id="reference-lake",
        entity_type="lake",
        canonical_name="Reference Lake",
        metadata={
            "source_name": "ili-balkhash-hydrography-v14.5q",
            "scope_status": "IN_SCOPE",
            "reference_layer_only": True,
        },
    )

    visible = compute_visible_entity_ids(
        {reference_lake.entity_id: reference_lake}, []
    )

    assert "reference-lake" not in visible
