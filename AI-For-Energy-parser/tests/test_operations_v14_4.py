from pathlib import Path
from datetime import (
    datetime,
    timedelta,
    timezone,
)

from src.operations.retention import (
    discover_cleanup_candidates,
    run_cleanup,
)


def _make_old(
    path: Path,
    days: int,
):
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    path.write_text(
        "{}",
        encoding="utf-8",
    )

    ts = (
        datetime.now(
            timezone.utc
        )
        - timedelta(
            days=days
        )
    ).timestamp()

    import os

    os.utime(
        path,
        (
            ts,
            ts,
        ),
    )


def test_v14_4_cleanup_dry_run(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(
        tmp_path
    )

    old_file = (
        Path(
            "storage/orchestration/runs"
        )
        / "old.json"
    )

    _make_old(
        old_file,
        40,
    )

    result = run_cleanup(
        apply=False,
        orchestration_days=30,
    )

    assert result.eligible == 1

    assert old_file.exists()


def test_v14_4_cleanup_apply(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(
        tmp_path
    )

    old_file = (
        Path(
            "storage/orchestration/logs"
        )
        / "old.jsonl"
    )

    _make_old(
        old_file,
        40,
    )

    result = run_cleanup(
        apply=True,
        orchestration_days=30,
    )

    assert result.deleted == 1

    assert not old_file.exists()


def test_v14_4_latest_is_protected(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(
        tmp_path
    )

    latest = (
        Path(
            "storage/orchestration/runs"
        )
        / "latest.json"
    )

    _make_old(
        latest,
        100,
    )

    candidates = (
        discover_cleanup_candidates(
            orchestration_days=1,
        )
    )

    assert all(
        row.path
        != str(latest)
        for row in candidates
    )

    assert latest.exists()


def test_v14_4_current_semantic_files_protected(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(
        tmp_path
    )

    root = Path(
        "storage/canonical/semantic"
    )

    relations = (
        root
        / "relations.jsonl"
    )

    assertions = (
        root
        / "assertions.jsonl"
    )

    _make_old(
        relations,
        100,
    )

    _make_old(
        assertions,
        100,
    )

    result = run_cleanup(
        apply=True,
        backup_days=1,
    )

    assert relations.exists()
    assert assertions.exists()

    assert result.deleted == 0
