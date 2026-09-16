from __future__ import annotations

from datetime import date


def current_three_calendar_year_window(
    today: date | None = None,
) -> tuple[date, date]:
    """Return the ingestion window: Jan 1 two years ago through today."""
    current = today or date.today()
    return date(current.year - 2, 1, 1), current


def clamp_to_current_window(
    start_date: date | None,
    end_date: date | None,
    *,
    today: date | None = None,
) -> tuple[date, date]:
    floor, ceiling = current_three_calendar_year_window(today)
    start = max(start_date or floor, floor)
    end = min(end_date or ceiling, ceiling)
    if end < start:
        raise ValueError(
            f"Requested temporal range does not overlap {floor}..{ceiling}"
        )
    return start, end
