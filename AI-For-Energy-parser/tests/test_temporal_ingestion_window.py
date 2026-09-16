from datetime import date

import pytest

from src.sources.temporal_window import (
    clamp_to_current_window,
    current_three_calendar_year_window,
)


def test_current_three_calendar_year_window_ends_today():
    assert current_three_calendar_year_window(date(2026, 9, 7)) == (
        date(2024, 1, 1),
        date(2026, 9, 7),
    )


def test_requested_archive_window_is_clamped_without_future_dates():
    assert clamp_to_current_window(
        date(2020, 1, 1),
        date(2026, 12, 31),
        today=date(2026, 9, 7),
    ) == (date(2024, 1, 1), date(2026, 9, 7))


def test_non_overlapping_old_window_is_rejected():
    with pytest.raises(ValueError, match="does not overlap"):
        clamp_to_current_window(
            date(2020, 1, 1),
            date(2022, 12, 31),
            today=date(2026, 9, 7),
        )
