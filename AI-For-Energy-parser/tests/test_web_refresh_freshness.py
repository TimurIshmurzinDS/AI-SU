from datetime import datetime, timedelta, timezone

from src.web_refresh.freshness import (
    source_is_stale,
)


def test_old_kegoc_fact_becomes_stale():
    now = datetime(
        2026,
        8,
        21,
        tzinfo=timezone.utc,
    )

    old = (
        now
        - timedelta(
            days=60
        )
    ).isoformat()

    assert source_is_stale(
        "kegoc",
        old,
        now=now,
    )


def test_recent_kegoc_fact_is_current():
    now = datetime(
        2026,
        8,
        21,
        tzinfo=timezone.utc,
    )

    recent = (
        now
        - timedelta(
            days=5
        )
    ).isoformat()

    assert not source_is_stale(
        "kegoc",
        recent,
        now=now,
    )
