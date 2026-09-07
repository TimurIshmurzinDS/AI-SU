from datetime import date

from src.core.enums import (
    AssetFormat,
    SourceOrigin,
)
from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.extraction.models import (
    SourceLocator,
)
from src.facts.entity_repair.kazhydromet import (
    KazhydrometOCREntityRepair,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)
from src.ingestion.models import (
    SourceAsset,
)


def asset():
    return SourceAsset(
        asset_id="a",
        ingestion_id="i",
        source_origin=(
            SourceOrigin.AUTO_DOWNLOAD
        ),
        original_filename="x.pdf",
        source_name="kazhydromet",
        publication_date=date(
            2026,
            8,
            21,
        ),
        region_hint="Zhambyl",
        detected_format=(
            AssetFormat.PDF
        ),
    )


def structured_row(
    name: str,
    row: int,
    *,
    critical: float,
    level: float,
    change: float = 0,
    discharge: float | None = None,
):
    values = [
        (
            "critical_level",
            critical,
            "cm",
        ),
        (
            "water_level",
            level,
            "cm",
        ),
        (
            "water_level_change",
            change,
            "cm",
        ),
    ]

    if (
        discharge
        is not None
    ):
        values.append(
            (
                "discharge",
                discharge,
                "m3/s",
            )
        )

    facts = []

    for index, (
        parameter,
        value,
        unit,
    ) in enumerate(
        values
    ):
        facts.append(
            CandidateFact(
                asset_id="a",
                domain="hydrology",
                entity_type=(
                    "hydrological_station"
                ),
                entity_raw=name,
                entity_key=(
                    name.casefold()
                ),
                parameter=parameter,
                value=value,
                unit=unit,
                observation_date=date(
                    2026,
                    8,
                    21,
                ),
                region="Zhambyl",
                confidence=0.72,
                extraction_method=(
                    "kazhydromet_table_evidence"
                ),
                evidence=[
                    FactEvidenceRef(
                        evidence_id=(
                            f"table_{row}_{index}"
                        ),
                        kind="table_row",
                        locator=(
                            SourceLocator(
                                asset_id="a",
                                page=1,
                                row=row,
                                table_id="hydro",
                            )
                        ),
                    )
                ],
            )
        )

    return facts


def ocr_block(
    text: str,
    y: float,
):
    return EvidenceUnit(
        asset_id="a",
        kind="ocr_text_block",
        content={
            "text":
            text
        },
        text=text,
        locator=(
            SourceLocator(
                asset_id="a",
                page=1,
                bbox=[
                    10.0,
                    y,
                    500.0,
                    y + 45.0,
                ],
            )
        ),
    )


def names(
    facts,
):
    return {
        fact.entity_raw
        for fact
        in facts
        if (
            fact.domain
            == "hydrology"
        )
    }


def test_partial_repair_does_not_require_equal_row_counts():
    facts = []

    facts.extend(
        structured_row(
            "lIIy broken A",
            1,
            critical=546,
            level=204,
            discharge=17.7,
        )
    )

    facts.extend(
        structured_row(
            "broken middle",
            2,
            critical=438,
            level=82,
        )
    )

    facts.extend(
        structured_row(
            "Ta,rac broken",
            3,
            critical=345,
            level=117,
            discharge=22.5,
        )
    )

    evidence = [
        ocr_block(
            (
                "р. Шу - с. Белбасар\n"
                "546\n"
                "204\n"
                "0\n"
                "17.7"
            ),
            100,
        ),
        # Middle row is missing from OCR on purpose.
        ocr_block(
            (
                "Талас өз. — Жасөркен а.\n"
                "345\n"
                "117\n"
                "0\n"
                "22.5"
            ),
            250,
        ),
    ]

    repaired, stats = (
        KazhydrometOCREntityRepair()
        .repair(
            asset(),
            evidence,
            facts,
        )
    )

    assert (
        stats["status"]
        == "partial_repair"
    )

    assert (
        stats[
            "repaired_entities"
        ]
        == 2
    )

    assert (
        "р. Шу - с. Белбасар"
        in names(
            repaired
        )
    )

    assert (
        "Талас өз. — Жасөркен а."
        in names(
            repaired
        )
    )

    assert (
        "broken middle"
        in names(
            repaired
        )
    )

    repaired_fact = next(
        fact
        for fact
        in repaired
        if (
            fact.entity_raw
            == "Талас өз. — Жасөркен а."
        )
    )

    assert (
        "ENTITY_REPAIRED_FROM_OCR"
        in repaired_fact
        .quality_flags
    )

    assert len(
        repaired_fact.evidence
    ) == 2


def test_single_unique_anchor_can_repair_when_other_values_are_missing():
    facts = []

    facts.extend(
        structured_row(
            "broken A",
            1,
            critical=546,
            level=204,
        )
    )

    facts.extend(
        structured_row(
            "broken B",
            2,
            critical=438,
            level=82,
        )
    )

    evidence = [
        ocr_block(
            (
                "Шу өз. — Ұланбел а.\n"
                "438\n"
                "garbled"
            ),
            180,
        ),
    ]

    repaired, stats = (
        KazhydrometOCREntityRepair()
        .repair(
            asset(),
            evidence,
            facts,
        )
    )

    assert (
        stats[
            "repaired_entities"
        ]
        == 1
    )

    assert (
        stats[
            "unique_anchor_matches"
        ]
        == 1
    )

    assert (
        "Шу өз. — Ұланбел а."
        in names(
            repaired
        )
    )


def test_ambiguous_identical_signatures_are_not_repaired():
    facts = []

    facts.extend(
        structured_row(
            "broken A",
            1,
            critical=500,
            level=100,
            discharge=2.0,
        )
    )

    facts.extend(
        structured_row(
            "broken B",
            2,
            critical=500,
            level=100,
            discharge=2.0,
        )
    )

    evidence = [
        ocr_block(
            (
                "Шу өз. — Бірінші а.\n"
                "500\n"
                "100\n"
                "0\n"
                "2.0"
            ),
            100,
        ),
        ocr_block(
            (
                "Шу өз. — Екінші а.\n"
                "500\n"
                "100\n"
                "0\n"
                "2.0"
            ),
            200,
        ),
    ]

    repaired, stats = (
        KazhydrometOCREntityRepair()
        .repair(
            asset(),
            evidence,
            facts,
        )
    )

    assert (
        stats[
            "repaired_entities"
        ]
        == 0
    )

    assert (
        stats[
            "ambiguous_entities"
        ]
        >= 1
    )

    assert (
        "broken A"
        in names(
            repaired
        )
    )

    assert (
        "broken B"
        in names(
            repaired
        )
    )


def test_unreadable_ocr_name_is_not_used_even_with_matching_numbers():
    facts = (
        structured_row(
            "broken native",
            1,
            critical=345,
            level=117,
            discharge=22.5,
        )
    )

    evidence = [
        ocr_block(
            (
                "Ta,rac XacepxeH a\n"
                "345\n"
                "117\n"
                "0\n"
                "22.5"
            ),
            100,
        ),
    ]

    repaired, stats = (
        KazhydrometOCREntityRepair()
        .repair(
            asset(),
            evidence,
            facts,
        )
    )

    assert (
        stats[
            "repaired_entities"
        ]
        == 0
    )

    assert (
        "broken native"
        in names(
            repaired
        )
    )
