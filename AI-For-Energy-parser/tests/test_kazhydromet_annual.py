from datetime import date

from src.sources.connectors.kazhydromet_annual import parse_annual_archive_html


def test_archive_discovery_respects_existing_window_and_does_not_invent_date():
    html = '''<a href="/2023.pdf">2023</a>
    <a href="/2024.pdf">2024</a><a href="/2025.pdf">2025</a>
    <a href="/2025.pdf">2025</a><a href="/2026.docx">2026</a>'''
    found = parse_annual_archive_html(
        html, page_url="https://www.kazhydromet.kz/archive",
        start_date=date(2024, 1, 1), end_date=date(2026, 9, 14),
    )
    assert [item.metadata["observation_year_candidate"] for item in found] == [2024, 2025]
    assert all(item.publication_date is None for item in found)
    assert found[0].url == "https://www.kazhydromet.kz/2024.pdf"
