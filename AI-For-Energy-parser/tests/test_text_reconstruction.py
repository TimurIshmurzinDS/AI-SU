from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.extraction.models import (
    SourceLocator,
)
from src.facts.text_extractor import (
    TextFactExtractor,
)
from src.facts.text_reconstruction import (
    OCRTextReconstructor,
    merge_reconstructed_evidence,
)


def ocr(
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
                    y + 20.0,
                ],
            )
        ),
    )


def test_reconstruction_recovers_cross_block_fact():
    evidence = [
        ocr(
            "Уровень воды составил",
            100,
        ),
        ocr(
            "204 см.",
            125,
        ),
        ocr(
            "Расход воды 17.7 м3/с.",
            150,
        ),
    ]

    reconstructed = (
        OCRTextReconstructor(
            window_size=3
        )
        .reconstruct(
            evidence
        )
    )

    assert reconstructed

    facts = []

    extractor = (
        TextFactExtractor()
    )

    for unit in reconstructed:
        facts.extend(
            extractor.extract(
                unit
            )
        )

    assert any(
        fact.parameter
        == "water_level"
        and fact.value
        == 204
        and fact.unit
        == "cm"
        for fact
        in facts
    )

    assert any(
        fact.parameter
        == "discharge"
        and fact.value
        == 17.7
        for fact
        in facts
    )


def test_reconstructed_evidence_is_replaced_not_duplicated():
    existing = [
        ocr(
            "A",
            10,
        ),
        EvidenceUnit(
            asset_id="a",
            kind=(
                "reconstructed_text_block"
            ),
            content={
                "text":
                "old"
            },
            text="old",
        ),
    ]

    generated = [
        EvidenceUnit(
            asset_id="a",
            kind=(
                "reconstructed_text_block"
            ),
            content={
                "text":
                "new"
            },
            text="new",
        )
    ]

    merged = (
        merge_reconstructed_evidence(
            existing,
            generated,
        )
    )

    assert sum(
        unit.kind
        == "reconstructed_text_block"
        for unit
        in merged
    ) == 1

    assert (
        merged[-1].text
        == "new"
    )
