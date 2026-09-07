from datetime import date

from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.dedup import (
    FactDeduplicator,
)
from src.facts.text_extractor import (
    TextFactExtractor,
)


def test_extracts_clean_text_numeric_facts():
    unit = EvidenceUnit(
        asset_id="asset_test",
        kind="text_block",
        content={
            "text":
            (
                "По состоянию на 21.08.2026 "
                "уровень воды составил 204 см, "
                "расход воды — 17.7 м3/с."
            )
        },
        text=(
            "По состоянию на 21.08.2026 "
            "уровень воды составил 204 см, "
            "расход воды — 17.7 м3/с."
        ),
    )

    facts = (
        TextFactExtractor()
        .extract(
            unit,
            publication_date=date(
                2026,
                8,
                21,
            ),
            region="Zhambyl",
        )
    )

    assert any(
        fact.value == 204
        and fact.unit == "cm"
        for fact
        in facts
    )

    assert any(
        fact.value == 17.7
        and fact.unit == "m3/s"
        for fact
        in facts
    )


def test_dedup_merges_evidence():
    extractor = (
        TextFactExtractor()
    )

    unit1 = EvidenceUnit(
        asset_id="a",
        kind="text_block",
        content={
            "text":
            "Уровень воды 204 см"
        },
        text=(
            "Уровень воды 204 см"
        ),
    )

    unit2 = EvidenceUnit(
        asset_id="a",
        kind="text_block",
        content={
            "text":
            "Уровень воды 204 см"
        },
        text=(
            "Уровень воды 204 см"
        ),
    )

    facts = []

    facts.extend(
        extractor.extract(
            unit1
        )
    )

    facts.extend(
        extractor.extract(
            unit2
        )
    )

    merged = (
        FactDeduplicator()
        .merge(
            facts
        )
    )

    assert len(
        merged
    ) == 1

    assert len(
        merged[0].evidence
    ) == 2
