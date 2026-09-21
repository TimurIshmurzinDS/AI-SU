import json
import subprocess
import sys

from pathlib import Path

import pytest

from src.orchestration.full_run import (
    FullRunResult,
    RunLogger,
    RunStage,
    build_plan,
    execute_stage,
)


def _names(plan):
    return [
        x.name
        for x in plan
    ]


def test_v14_1_keeps_incremental_plan():
    plan = build_plan(
        apply=False,
        source=None,
        changed_only=False,
    )

    assert _names(plan) == [
        "source-registry-ingestion",
        "web-refresh-project",
        "web-assets-run",
        "promote-web-assets",
        "web-relations-canonical",
        "web-relations-graph",
        "ile-balkhash-scope-finalize",
    ]

    assert (
        "web-project"
        not in _names(plan)
    )


def test_v14_1_changed_only():
    plan = build_plan(
        apply=False,
        source=None,
        changed_only=True,
    )

    assert _names(plan) == [
        "web-refresh-project",
        "web-relations-canonical",
        "web-relations-graph",
        "ile-balkhash-scope-finalize",
    ]


def test_v14_1_apply_forwarded():
    plan = build_plan(
        apply=True,
        source=None,
        changed_only=False,
    )

    for stage in plan:
        if stage.name == "graph-load-global":
            continue
        assert "--apply" in stage.command


def test_v14_1_logger_jsonl(
    tmp_path,
):
    logger = RunLogger(
        "test_v14_1"
    )

    logger.path = (
        tmp_path
        / "run.jsonl"
    )

    logger.emit(
        "hello",
        value=42,
    )

    line = logger.path.read_text(
        encoding="utf-8",
    ).strip()

    payload = json.loads(line)

    assert payload[
        "event"
    ] == "hello"

    assert payload[
        "value"
    ] == 42


def test_v14_1_stage_success(
    tmp_path,
):
    logger = RunLogger(
        "test_success"
    )

    logger.path = (
        tmp_path
        / "success.jsonl"
    )

    stage = RunStage(
        name="test",
        command=[
            sys.executable,
            "-c",
            "print('ok')",
        ],
    )

    execute_stage(
        stage,
        timeout_seconds=10,
        retries=0,
        retry_backoff_seconds=0,
        logger=logger,
    )

    assert stage.status == "SUCCESS"
    assert stage.attempts == 1
    assert stage.return_code == 0


def test_v14_1_stage_failure(
    tmp_path,
):
    logger = RunLogger(
        "test_failure"
    )

    logger.path = (
        tmp_path
        / "failure.jsonl"
    )

    stage = RunStage(
        name="test",
        command=[
            sys.executable,
            "-c",
            "raise SystemExit(7)",
        ],
    )

    execute_stage(
        stage,
        timeout_seconds=10,
        retries=0,
        retry_backoff_seconds=0,
        logger=logger,
    )

    assert stage.status == "FAILED"
    assert stage.return_code == 7


def test_v14_1_timeout(
    tmp_path,
):
    logger = RunLogger(
        "test_timeout"
    )

    logger.path = (
        tmp_path
        / "timeout.jsonl"
    )

    stage = RunStage(
        name="test",
        command=[
            sys.executable,
            "-c",
            (
                "import time; "
                "time.sleep(3)"
            ),
        ],
    )

    execute_stage(
        stage,
        timeout_seconds=1,
        retries=0,
        retry_backoff_seconds=0,
        logger=logger,
    )

    assert stage.status == "FAILED"
    assert stage.timed_out is True
