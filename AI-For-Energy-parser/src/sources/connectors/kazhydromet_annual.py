"""Public Kazhydromet EDS annual archive discovery for the IBB basin.

Discovery is deliberately separate from downloading: the existing
AutomaticHarvester owns Raw/Bronze ingestion, checksums and manifests.
"""

from __future__ import annotations

from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.sources.connectors.base import BaseConnector
from src.sources.connectors.http import GenericHTMLConnector
from src.sources.models import DiscoveredResource
from src.sources.temporal_window import clamp_to_current_window


ARCHIVE_URL = (
    "https://www.kazhydromet.kz/ru/gidrologiya/"
    "basseyny-rek-oz-balkash-i-alakol-2002-2024"
)


def parse_annual_archive_html(
    html: str, *, page_url: str, start_date: date, end_date: date
) -> list[DiscoveredResource]:
    """Return only linked PDF years overlapping the requested window.

    An annual document's year is not an observation or publication date.
    We therefore keep it in metadata and leave publication_date unset.
    """
    soup = BeautifulSoup(html, "html.parser")
    found: dict[str, DiscoveredResource] = {}
    for anchor in soup.select("a[href]"):
        label = anchor.get_text(" ", strip=True)
        if not (len(label) == 4 and label.isdigit()):
            continue
        year = int(label)
        if year < start_date.year or year > end_date.year:
            continue
        url = urljoin(page_url, anchor["href"])
        if not url.lower().split("?", 1)[0].endswith(".pdf"):
            continue
        found[url] = DiscoveredResource(
            url=url,
            source_page_url=page_url,
            label=f"ЕДС Балхаш–Алаколь {year}",
            region="Ile–Balkhash",
            suspected_format="pdf",
            metadata={
                "connector": "kazhydromet",
                "kazhydromet_product": "eds_annual_ibb",
                "observation_year_candidate": year,
                "year_basis": "archive_link_label",
            },
        )
    return sorted(found.values(), key=lambda item: item.metadata["observation_year_candidate"])


class KazhydrometAnnualConnector(BaseConnector):
    name = "kazhydromet"

    def __init__(self, http: GenericHTMLConnector | None = None):
        self.http = http or GenericHTMLConnector()

    def discover(
        self, *, start_date: date | None = None,
        end_date: date | None = None, limit: int | None = None
    ) -> list[DiscoveredResource]:
        start, end = clamp_to_current_window(start_date, end_date)
        html, final_url = self.http.fetch_html(ARCHIVE_URL)
        resources = parse_annual_archive_html(
            html, page_url=final_url, start_date=start, end_date=end
        )
        return resources[:limit] if limit is not None else resources
