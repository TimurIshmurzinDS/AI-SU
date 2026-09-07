from src.web_assets.discovery import (
    classify_type,
    extension_from_url,
)
from src.web_assets.policies import (
    POLICIES,
)


def test_extension_classification():
    assert (
        extension_from_url(
            "https://example.org/data/file.xlsx?x=1"
        )
        == ".xlsx"
    )

    assert (
        classify_type(
            ".xlsx"
        )
        == "excel"
    )

    assert (
        classify_type(
            ".zip"
        )
        == "zip"
    )


def test_sources_have_host_allowlists():
    for policy in (
        POLICIES.values()
    ):
        assert (
            policy.allowed_hosts
        )

        assert (
            policy.max_download_bytes
            > 0
        )
