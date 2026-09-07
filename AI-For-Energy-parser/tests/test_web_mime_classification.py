from src.web_assets.discovery import (
    classify_mime,
)


def test_html_is_navigation_not_binary_asset():
    assert (
        classify_mime(
            "text/html; charset=utf-8"
        )
        == "html"
    )


def test_downloadable_mimes_are_classified():
    assert (
        classify_mime(
            "application/pdf"
        )
        == "pdf"
    )

    assert (
        classify_mime(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        == "excel"
    )

    assert (
        classify_mime(
            "application/zip"
        )
        == "zip"
    )
