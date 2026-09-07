from src.web_assets.discovery import (
    BINARY_EXTENSIONS_RE,
    _LinkParser,
)


def test_embedded_binary_url_is_detected():
    html = '<script>window.file="https://example.org/data/tracker.xlsx";</script>'
    matches = BINARY_EXTENSIONS_RE.findall(html)
    assert "https://example.org/data/tracker.xlsx" in matches


def test_embedded_pdf_with_query_is_detected():
    html = '<script>const u="https://example.org/files/report.pdf?download=1";</script>'
    matches = BINARY_EXTENSIONS_RE.findall(html)
    assert "https://example.org/files/report.pdf?download=1" in matches


def test_non_binary_html_url_is_not_detected():
    html = '<a href="https://example.org/download-data">Download data</a>'
    matches = BINARY_EXTENSIONS_RE.findall(html)
    assert matches == []


def test_form_and_data_urls_are_collected():
    parser = _LinkParser()
    parser.feed(
        '<form action="/download/file"></form>'
        '<div data-download-url="/files/report.pdf"></div>'
    )
    assert "/download/file" in parser.forms
    assert "/files/report.pdf" in parser.data_urls
