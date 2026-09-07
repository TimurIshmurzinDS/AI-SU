from datetime import date

import pytest

from src.backfill.service import (
    BackfillAsset,
    _parse_display_date,
    _parse_iso_date,
    _stable_key,
)


def test_v14_5_date_parsing():
    assert (
        _parse_iso_date(
            "2025-01-01"
        )
        == date(
            2025,
            1,
            1,
        )
    )

    assert (
        _parse_display_date(
            "25.04.2025"
        )
        == date(
            2025,
            4,
            25,
        )
    )


def test_v14_5_stable_key():
    item = BackfillAsset(
        source="kazhydromet",
        publication_date=(
            "2025-04-25"
        ),
        url="https://example.org/a.pdf",
    )

    assert (
        _stable_key(item)
        == _stable_key(item)
    )


def test_v14_5_stable_key_changes():
    a = BackfillAsset(
        source="kazhydromet",
        publication_date=(
            "2025-04-25"
        ),
        url="https://example.org/a.pdf",
    )

    b = BackfillAsset(
        source="kazhydromet",
        publication_date=(
            "2025-04-26"
        ),
        url="https://example.org/a.pdf",
    )

    assert (
        _stable_key(a)
        != _stable_key(b)
    )
