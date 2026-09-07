from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.text_extractor import (
    TextFactExtractor,
)


def test_text_extractor_accepts_ocr_text():
    unit = EvidenceUnit(
        asset_id="a",
        kind="ocr_text_block",
        content={
            "text":
            (
                "Уровень воды 204 см. "
                "Расход воды 17.7 м3/с."
            )
        },
        text=(
            "Уровень воды 204 см. "
            "Расход воды 17.7 м3/с."
        ),
    )

    facts = (
        TextFactExtractor()
        .extract(
            unit
        )
    )

    assert any(
        fact.value == 204
        for fact
        in facts
    )

    assert any(
        fact.value == 17.7
        for fact
        in facts
    )
