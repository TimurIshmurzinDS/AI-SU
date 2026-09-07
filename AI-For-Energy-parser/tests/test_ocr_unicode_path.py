from pathlib import Path

from src.ocr.doctor import (
    _is_ascii_path,
    choose_languages,
)


def test_ascii_path_detection():
    assert (
        _is_ascii_path(
            Path(
                r"C:\Users\Public\OCR\tessdata"
            )
        )
        is True
    )

    assert (
        _is_ascii_path(
            Path(
                r"C:\Users\Камилла\tessdata"
            )
        )
        is False
    )


def test_choose_languages_keeps_requested_order():
    selected, missing = (
        choose_languages(
            [
                "kaz",
                "rus",
                "eng",
            ],
            [
                "eng",
                "rus",
                "kaz",
                "osd",
            ],
        )
    )

    assert selected == [
        "kaz",
        "rus",
        "eng",
    ]

    assert missing == []
