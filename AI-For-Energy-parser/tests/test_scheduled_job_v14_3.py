import sys

from src.orchestration.scheduled_job import (
    EXIT_ACCEPTANCE_FAILED,
    EXIT_BOTH_FAILED,
    EXIT_PIPELINE_FAILED,
    EXIT_SUCCESS,
    build_acceptance_command,
    build_pipeline_command,
    compute_exit_code,
)


def test_v14_3_success_exit_code():
    assert (
        compute_exit_code(
            0,
            0,
        )
        == EXIT_SUCCESS
    )


def test_v14_3_pipeline_failure():
    assert (
        compute_exit_code(
            1,
            0,
        )
        == EXIT_PIPELINE_FAILED
    )


def test_v14_3_acceptance_failure():
    assert (
        compute_exit_code(
            0,
            1,
        )
        == EXIT_ACCEPTANCE_FAILED
    )


def test_v14_3_both_failure():
    assert (
        compute_exit_code(
            1,
            1,
        )
        == EXIT_BOTH_FAILED
    )


def test_v14_3_pipeline_is_apply():
    command = build_pipeline_command()

    assert command[:4] == [
        sys.executable,
        "-m",
        "src.cli",
        "run-full",
    ]

    assert "--apply" in command

    assert (
        "web-project"
        not in command
    )


def test_v14_3_changed_only_forwarded():
    command = build_pipeline_command(
        changed_only=True
    )

    assert (
        "--changed-only"
        in command
    )


def test_v14_3_runner_options_forwarded():
    command = build_pipeline_command(
        stage_timeout=600,
        retries=4,
        retry_backoff=7.5,
    )

    assert (
        command[
            command.index(
                "--stage-timeout"
            )
            + 1
        ]
        == "600"
    )

    assert (
        command[
            command.index(
                "--retries"
            )
            + 1
        ]
        == "4"
    )

    assert (
        command[
            command.index(
                "--retry-backoff"
            )
            + 1
        ]
        == "7.5"
    )


def test_v14_3_acceptance_is_strict():
    command = (
        build_acceptance_command()
    )

    assert command == [
        sys.executable,
        "-m",
        "src.cli",
        "production-check",
        "--strict",
    ]
