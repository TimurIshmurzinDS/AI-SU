from src.sources.crawler.discovery import (
    discover_from_html,
)


def test_html_discovery_splits_pages_and_resources():
    html = """
    <html>
      <head><title>Hydro source</title></head>
      <body>
        <a href="/about">About</a>
        <a href="/files/data.xlsx">Download XLSX</a>
        <a href="/download">Download data</a>
        <img src="/img/map.png" alt="Map">
        <iframe src="https://charts.example.org/1"></iframe>
      </body>
    </html>
    """

    result = discover_from_html(
        html,
        page_url=(
            "https://example.org/start"
        ),
    )

    assert result.title == (
        "Hydro source"
    )

    page_urls = {
        item.url
        for item
        in result.page_links
    }

    assert (
        "https://example.org/about"
        in page_urls
    )

    kinds = {
        item.kind
        for item
        in result.resources
    }

    assert {
        "file",
        "download_link",
        "image",
        "embed",
    } <= kinds
