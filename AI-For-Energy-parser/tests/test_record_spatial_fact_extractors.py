from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.record_extractor import (
    RecordFactExtractor,
)
from src.facts.spatial_extractor import (
    SpatialFactExtractor,
)


def test_record_fields_become_candidates():
    unit = EvidenceUnit(
        asset_id="a",
        kind="record",
        content={
            "record": {
                "river":
                "Shu",

                "level":
                204,
            }
        },
    )

    facts = (
        RecordFactExtractor()
        .extract(
            unit
        )
    )

    assert {
        fact.parameter
        for fact
        in facts
    } == {
        "river",
        "level",
    }


def test_spatial_geometry_is_preserved_as_candidate():
    unit = EvidenceUnit(
        asset_id="a",
        kind="spatial_feature",
        content={
            "geometry": {
                "type":
                "Point",

                "coordinates":
                [
                    75.0,
                    43.0,
                ],
            },
            "properties": {
                "name":
                "Station A"
            },
            "original_crs":
            "EPSG:4326",
        },
    )

    facts = (
        SpatialFactExtractor()
        .extract(
            unit
        )
    )

    assert any(
        fact.parameter
        == "geometry"
        for fact
        in facts
    )

    assert any(
        fact.parameter
        == "name"
        for fact
        in facts
    )
