from src.web_assets.service import (
    RETRY_PARSE_STATUSES,
)


def test_failed_or_unavailable_assets_are_retryable():
    assert (
        "PARSER_BRIDGE_UNAVAILABLE"
        in RETRY_PARSE_STATUSES
    )

    assert (
        "PARSE_FAILED"
        in RETRY_PARSE_STATUSES
    )

    assert (
        "DOWNLOADED"
        in RETRY_PARSE_STATUSES
    )

    assert (
        "PARSED"
        not in RETRY_PARSE_STATUSES
    )
