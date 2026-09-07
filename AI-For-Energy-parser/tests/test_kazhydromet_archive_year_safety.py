from datetime import date

from src.sources.connectors.http import (
    GenericHTMLConnector,
    parse_date_from_text,
)


def test_two_digit_year_beats_default_year():
    assert (
        parse_date_from_text(
            "gb-28-03-26-zhet-su.pdf",
            default_year=2025,
        )
        == date(2026, 3, 28)
    )


def test_wrong_year_file_is_filtered_out_even_with_default_year():
    html = """
    <html><body>
      <div>
        <a href="/uploads/gb-28-03-26-zhet-su.pdf">PDF</a>
      </div>
    </body></html>
    """
    connector = GenericHTMLConnector()
    resources = connector.parse_html(
        html,
        page_url="https://www.kazhydromet.kz/ru/gidrologiya/oblast-zhet-su",
        region="Jetisu",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        default_year=2025,
        include_undated=False,
    )
    assert resources == []


def test_true_2025_file_is_kept():
    html = """
    <html><body>
      <div>
        <a href="/uploads/gb-28-03-25-zhet-su.pdf">PDF</a>
      </div>
    </body></html>
    """
    connector = GenericHTMLConnector()
    resources = connector.parse_html(
        html,
        page_url="https://www.kazhydromet.kz/ru/gidrologiya/oblast-zhet-su/2025",
        region="Jetisu",
        start_date=date(2025, 1, 1),
        end_date=date(2025, 12, 31),
        default_year=2025,
        include_undated=False,
    )
    assert len(resources) == 1
    assert resources[0].publication_date == date(2025, 3, 28)
