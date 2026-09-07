from __future__ import annotations

from datetime import datetime, timedelta, timezone


DEFAULT_STALE_DAYS = {
    "kegoc":
    45,

    "gem-hydropower":
    210,

    "iha-outlook-2025":
    400,
}


def parse_dt(
    value: str,
) -> datetime:
    return datetime.fromisoformat(
        value.replace(
            "Z",
            "+00:00",
        )
    )


def source_is_stale(
    source_name: str,
    last_seen_at: str,
    *,
    now: datetime | None = None,
) -> bool:
    now = (
        now
        or datetime.now(
            timezone.utc
        )
    )

    threshold = (
        DEFAULT_STALE_DAYS.get(
            source_name,
            90,
        )
    )

    last_seen = parse_dt(
        last_seen_at
    )

    return (
        now
        - last_seen
        > timedelta(
            days=threshold
        )
    )
