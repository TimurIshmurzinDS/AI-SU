from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.ocr.doctor import (
    choose_languages,
)
from src.ocr.evidence import (
    merge_ocr_evidence,
)


def unit(
    kind: str,
    text: str,
):
    return EvidenceUnit(
        asset_id="a",
        kind=kind,
        content={
            "text":
            text
        },
        text=text,
    )


def test_choose_languages():
    selected, missing = (
        choose_languages(
            [
                "kaz",
                "rus",
                "eng",
            ],
            [
                "rus",
                "eng",
            ],
        )
    )

    assert selected == [
        "rus",
        "eng",
    ]

    assert missing == [
        "kaz"
    ]


def test_ocr_evidence_is_idempotently_replaced():
    existing = [
        unit(
            "text_block",
            "native"
        ),
        unit(
            "ocr_text_block",
            "old ocr"
        ),
    ]

    generated = [
        unit(
            "ocr_text_block",
            "new ocr"
        )
    ]

    merged = (
        merge_ocr_evidence(
            existing,
            generated,
        )
    )

    assert [
        item.kind
        for item
        in merged
    ] == [
        "text_block",
        "ocr_text_block",
    ]

    assert merged[
        1
    ].text == "new ocr"
