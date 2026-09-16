from datetime import date

from src.sources.connectors.kazhydromet import KazhydrometConnector


def test_connector_clamps_dates_and_excludes_office_viewer(monkeypatch):
    html = """
    <html><body>
      <a href="/uploads/files_calendar/1/file/gidro-31-12-2023.pdf">31.12.2023</a>
      <a href="/uploads/files_calendar/2/file/gidro-04-09-2026.pdf">04.09.2026</a>
      <a href="https://view.officeapps.live.com/op/view.aspx?src=x.docx">04.09.2026</a>
      <a href="/uploads/files_calendar/3/file/gidro-31-12-2026.pdf">31.12.2026</a>
    </body></html>
    """
    connector = KazhydrometConnector()
    monkeypatch.setattr(
        connector.http,
        "fetch_html",
        lambda url, params=None: (html, url),
    )

    resources = connector.discover(
        regions=["almaty"],
        start_date=date(2020, 1, 1),
        end_date=date(2026, 12, 31),
    )

    assert [item.publication_date for item in resources] == [date(2026, 9, 4)]
    assert all("officeapps" not in item.url for item in resources)
