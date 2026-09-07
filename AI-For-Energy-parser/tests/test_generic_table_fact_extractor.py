from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.generic_table_extractor import (
    GenericTableFactExtractor,
)


def test_unknown_table_still_produces_candidate_facts():
    unit = EvidenceUnit(
        asset_id="a",
        kind="table_row",
        content={
            "table_id":
            "t1",

            "columns": [
                "Plant Name",
                "Capacity MW",
                "Region",
            ],

            "values": {
                "Plant Name":
                "Example HPP",

                "Capacity MW":
                300,

                "Region":
                "Almaty",
            },
        },
    )

    facts = (
        GenericTableFactExtractor()
        .extract(
            unit
        )
    )

    assert len(
        facts
    ) == 3

    assert any(
        fact.parameter
        == "capacity_mw"
        and fact.value
        == 300
        for fact
        in facts
    )

    assert all(
        fact.entity_raw
        == "Example HPP"
        for fact
        in facts
    )
