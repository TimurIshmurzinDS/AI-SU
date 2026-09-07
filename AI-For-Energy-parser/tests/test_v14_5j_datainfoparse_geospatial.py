from types import SimpleNamespace

from src.graph import vocab
from src.graph.entity_metadata import project_entity_metadata
from src.importers.datainfoparse import (
    coordinate_profile,
    normalize_region,
    should_skip_archive_member,
    split_organizations,
    valid_kz_coordinate,
)


def test_archive_exclusions():
    assert should_skip_archive_member("vg_code.txt")
    assert should_skip_archive_member("Ruleset_waterdb.pie")
    assert should_skip_archive_member("smart_water_final_model.ttl")
    assert not should_skip_archive_member("DataAugust.xlsx")
    assert not should_skip_archive_member("Dataframe2.csv")


def test_region_aliases():
    canonical, aliases = normalize_region("Abai Region")
    assert canonical == "Abay Region"
    assert "Abai Region" in aliases

    canonical, _ = normalize_region("East Kazakhstan")
    assert canonical == "East Kazakhstan Region"


def test_owner_percentage_parser():
    assert split_organizations("Samruk-Energo JSC [100%]") == [
        ("Samruk-Energo JSC", 100.0)
    ]


def test_kazakhstan_coordinate_envelope():
    assert valid_kz_coordinate(50.3989, 81.0675)
    assert not valid_kz_coordinate(-33.0, 18.0)


def test_metadata_projection_is_map_ready():
    triples = set()
    entity = SimpleNamespace(
        entity_id="plant1",
        metadata={
            "latitude": 50.3989,
            "longitude": 81.0675,
            "coordinate_crs": "EPSG:4326",
            "wkt": "POINT(81.0675 50.3989)",
            "capacity_mw": 702.0,
            "gem_location_id": "L100000602325",
        },
    )
    project_entity_metadata(triples, entity)
    text = "\n".join(sorted(triples))

    assert vocab.LATITUDE in text
    assert vocab.LONGITUDE in text
    assert "50.3989" in text
    assert "81.0675" in text
    assert "EPSG:4326" in text
    assert "POINT(81.0675 50.3989)" in text


def test_facility_coordinate_profile_does_not_pick_arbitrary_first_point():
    profile = coordinate_profile(
        [
            {"Latitude": "42.3", "Longitude": "54.9"},
            {"Latitude": "43.2", "Longitude": "52.4"},
        ]
    )
    assert profile["coordinate_mode"] == "multi_point_units"
    assert profile["latitude"] is None
    assert profile["longitude"] is None
    assert profile["map_ready"] is False
    assert len(profile["coordinate_variants"]) == 2


def test_facility_coordinate_profile_uses_single_exact_point():
    profile = coordinate_profile(
        [
            {"Latitude": "50.3989", "Longitude": "81.0675"},
            {"Latitude": "50.3989", "Longitude": "81.0675"},
        ]
    )
    assert profile["coordinate_mode"] == "single_source_point"
    assert profile["latitude"] == 50.3989
    assert profile["longitude"] == 81.0675
    assert profile["wkt"] == "POINT(81.0675 50.3989)"
    assert profile["map_ready"] is True
