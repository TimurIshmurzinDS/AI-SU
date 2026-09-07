from datetime import date

from bs4 import BeautifulSoup

from src.sources.connectors.http import (
    GenericHTMLConnector,
    extract_date_for_anchor,
    parse_date_from_text,
)


def test_parse_full_dates():
    assert (
        parse_date_from_text(
            "20.08.2026"
        )
        == date(2026, 8, 20)
    )

    assert (
        parse_date_from_text(
            "2026-08-20"
        )
        == date(2026, 8, 20)
    )


def test_parse_day_month_with_default_year():
    assert (
        parse_date_from_text(
            "zhambyl-egb-20-08.pdf",
            default_year=2026,
        )
        == date(2026, 8, 20)
    )


def test_extract_date_from_parent_when_anchor_empty():
    html = """
    <div class="item">
        <span>20.08.2026</span>
        <a href="/files/zhambyl-egb-20-08.pdf">
            <img src="/pdf.png">
        </a>
    </div>
    """

    soup = BeautifulSoup(
        html,
        "lxml",
    )

    anchor = soup.find("a")

    parsed, evidence = (
        extract_date_for_anchor(
            anchor,
            (
                "https://example.org/files/"
                "zhambyl-egb-20-08.pdf"
            ),
            default_year=2026,
        )
    )

    assert parsed == date(
        2026,
        8,
        20,
    )

    assert evidence is not None


def test_date_range_excludes_march_and_keeps_august():
    html = """
    <html>
      <body>
        <div>
          <span>01.03.2026</span>
          <a href="/files/zhambyl-egb-01-03.pdf">
            <img src="pdf.png">
          </a>
        </div>

        <div>
          <span>20.08.2026</span>
          <a href="/files/zhambyl-egb-20-08.pdf">
            <img src="pdf.png">
          </a>
        </div>
      </body>
    </html>
    """

    connector = (
        GenericHTMLConnector()
    )

    resources = (
        connector.parse_html(
            html,
            page_url=(
                "https://example.org/"
                "region"
            ),
            region="Zhambyl",
            start_date=date(
                2026,
                8,
                1,
            ),
            end_date=date(
                2026,
                8,
                21,
            ),
            default_year=2026,
            include_undated=False,
        )
    )

    assert len(resources) == 1

    assert (
        resources[0]
        .publication_date
        == date(2026, 8, 20)
    )


def test_undated_direct_file_does_not_bypass_date_filter():
    html = """
    <html>
      <body>
        <a href="/files/unknown.pdf">
            Download
        </a>
      </body>
    </html>
    """

    connector = (
        GenericHTMLConnector()
    )

    resources = (
        connector.parse_html(
            html,
            page_url=(
                "https://example.org/"
                "region"
            ),
            start_date=date(
                2026,
                8,
                1,
            ),
            end_date=date(
                2026,
                8,
                21,
            ),
        )
    )

    assert resources == []


def test_newest_first():
    html = """
    <html>
      <body>
        <div>
          <span>03.08.2026</span>
          <a href="/files/a.pdf"></a>
        </div>

        <div>
          <span>20.08.2026</span>
          <a href="/files/b.pdf"></a>
        </div>

        <div>
          <span>10.08.2026</span>
          <a href="/files/c.pdf"></a>
        </div>
      </body>
    </html>
    """

    connector = (
        GenericHTMLConnector()
    )

    resources = (
        connector.parse_html(
            html,
            page_url=(
                "https://example.org/"
            ),
            start_date=date(
                2026,
                8,
                1,
            ),
            end_date=date(
                2026,
                8,
                21,
            ),
            default_year=2026,
        )
    )

    assert [
        item.publication_date
        for item in resources
    ] == [
        date(2026, 8, 20),
        date(2026, 8, 10),
        date(2026, 8, 3),
    ]
