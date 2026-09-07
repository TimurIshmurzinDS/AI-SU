from src.sources.crawler.urltools import (
    canonicalize_url,
    is_downloadable_url,
)


def test_canonical_url_removes_tracking_and_fragment():
    actual = canonicalize_url(
        (
            "HTTPS://Example.COM/a//b?"
            "utm_source=x&b=2&a=1#section"
        )
    )

    assert actual == (
        "https://example.com/a/b?"
        "a=1&b=2"
    )


def test_downloadable_url_recognizes_data_files():
    assert is_downloadable_url(
        "https://example.org/data.xlsx"
    )

    assert is_downloadable_url(
        "https://example.org/report.pdf?x=1"
    )

    assert not is_downloadable_url(
        "https://example.org/page"
    )
