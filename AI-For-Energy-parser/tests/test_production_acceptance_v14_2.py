from src.production.acceptance import (
    AcceptanceCheck,
    AcceptanceResult,
    result_to_dict,
)


def test_v14_2_result_healthy():
    result = AcceptanceResult(
        checks=[
            AcceptanceCheck(
                name="a",
                status="PASS",
                message="ok",
            )
        ],
        passed=1,
        warned=0,
        failed=0,
    )

    assert result.healthy is True


def test_v14_2_result_unhealthy():
    result = AcceptanceResult(
        checks=[
            AcceptanceCheck(
                name="a",
                status="FAIL",
                message="bad",
            )
        ],
        passed=0,
        warned=0,
        failed=1,
    )

    assert result.healthy is False


def test_v14_2_result_serialization():
    result = AcceptanceResult(
        checks=[
            AcceptanceCheck(
                name="storage",
                status="PASS",
                message="ok",
                details={
                    "value": 1,
                },
            )
        ],
        passed=1,
        warned=0,
        failed=0,
    )

    payload = result_to_dict(
        result
    )

    assert payload[
        "healthy"
    ] is True

    assert payload[
        "checks"
    ][0]["name"] == "storage"
