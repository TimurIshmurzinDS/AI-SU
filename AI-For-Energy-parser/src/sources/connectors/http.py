from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

import httpx
from bs4 import BeautifulSoup, Tag

from src.sources.models import DiscoveredResource


DOWNLOAD_EXTENSIONS = {
    ".pdf",
    ".xlsx",
    ".xls",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
    ".xml",
    ".txt",
    ".zip",
    ".geojson",
    ".gpkg",
    ".shp",
    ".kml",
    ".kmz",
    ".parquet",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
}


DATE_PATTERNS = [
    # dd.mm.yyyy / dd-mm-yyyy / dd/mm/yyyy
    re.compile(r"(?<!\d)(\d{1,2})[.\-/](\d{1,2})[.\-/](20\d{2})(?!\d)"),
    # yyyy.mm.dd / yyyy-mm-dd / yyyy/mm/dd
    re.compile(r"(?<!\d)(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})(?!\d)"),
    # dd mm yyyy
    re.compile(r"(?<!\d)(\d{1,2})\s+(\d{1,2})\s+(20\d{2})(?!\d)"),
]


DAY_MONTH_PATTERNS = [
    re.compile(r"(?<!\d)(\d{1,2})[.\-_](\d{1,2})(?!\d)"),
]

# Kazhydromet filenames often encode a real two-digit year.
SHORT_YEAR_DATE_PATTERN = re.compile(
    r"(?<!\d)(\d{1,2})[.\-_/](\d{1,2})[.\-_/](\d{2})(?!\d)"
)


def parse_date_from_text(
    text: str,
    *,
    default_year: int | None = None,
) -> date | None:
    cleaned = " ".join(
        unquote(text)
        .replace("\xa0", " ")
        .split()
    )

    # dd.mm.yyyy
    match = DATE_PATTERNS[0].search(cleaned)
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            pass

    # yyyy-mm-dd
    match = DATE_PATTERNS[1].search(cleaned)
    if match:
        year, month, day = map(int, match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            pass

    # dd mm yyyy
    match = DATE_PATTERNS[2].search(cleaned)
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            pass

    # dd.mm.yy / dd-mm-yy / dd/mm/yy
    # Stronger evidence than a caller supplied default_year.
    match = SHORT_YEAR_DATE_PATTERN.search(cleaned)
    if match:
        day, month, short_year = map(int, match.groups())
        year = 2000 + short_year
        try:
            return date(year, month, day)
        except ValueError:
            pass

    # Some Kazhydromet filenames contain only dd-mm / dd_mm.
    # Use this only when the caller knows the page year.
    if default_year is not None:
        for pattern in DAY_MONTH_PATTERNS:
            for match in pattern.finditer(cleaned):
                day, month = map(int, match.groups())

                if 1 <= day <= 31 and 1 <= month <= 12:
                    try:
                        return date(default_year, month, day)
                    except ValueError:
                        continue

    return None


def suspected_format_from_url(url: str) -> str | None:
    suffix = (
        Path(urlparse(url).path)
        .suffix
        .lower()
        .lstrip(".")
    )
    return suffix or None


def _candidate_contexts(anchor: Tag, absolute_url: str) -> list[str]:
    """
    Build increasingly broad text contexts around an <a>.

    Kazhydromet sometimes uses an icon/empty anchor for the PDF itself and places
    the visible date in the containing row/block. Therefore anchor text alone is
    insufficient.
    """
    contexts: list[str] = []

    def add(value):
        if value is None:
            return

        text = " ".join(str(value).replace("\xa0", " ").split())

        if text and text not in contexts:
            contexts.append(text)

    add(anchor.get_text(" ", strip=True))
    add(anchor.get("title"))
    add(anchor.get("aria-label"))
    add(anchor.get("download"))
    add(anchor.get("href"))
    add(absolute_url)

    # Immediate sibling text is useful for structures like:
    # <span>20.08.2026</span><a href="file.pdf">...</a>
    previous = anchor.previous_sibling
    next_ = anchor.next_sibling

    if previous is not None:
        try:
            add(previous.get_text(" ", strip=True))
        except AttributeError:
            add(previous)

    if next_ is not None:
        try:
            add(next_.get_text(" ", strip=True))
        except AttributeError:
            add(next_)

    # Parent and grandparent are deliberately included last because they can
    # contain more unrelated text.
    parent = anchor.parent

    if isinstance(parent, Tag):
        add(parent.get_text(" ", strip=True))

        grandparent = parent.parent

        if isinstance(grandparent, Tag):
            add(grandparent.get_text(" ", strip=True))

    return contexts


def extract_date_for_anchor(
    anchor: Tag,
    absolute_url: str,
    *,
    default_year: int | None = None,
) -> tuple[date | None, str | None]:
    """
    Return (publication_date, evidence_text).
    """
    for context in _candidate_contexts(anchor, absolute_url):
        parsed = parse_date_from_text(
            context,
            default_year=default_year,
        )

        if parsed is not None:
            return parsed, context

    return None, None


class GenericHTMLConnector:
    """
    Generic public HTML link discovery.

    Important rule:
    If the caller supplies a date window, undated resources are excluded by
    default. This prevents old/unknown documents from silently bypassing the
    requested period.
    """

    name = "generic_html"

    def __init__(
        self,
        *,
        timeout: float = 30.0,
        user_agent: str = "HydroDataPlatform/0.1 (+research ingestion)",
    ):
        self.timeout = timeout
        self.headers = {
            "User-Agent": user_agent,
        }

    def fetch_html(
        self,
        url: str,
        *,
        params: dict | None = None,
    ) -> tuple[str, str]:
        with httpx.Client(
            follow_redirects=True,
            timeout=self.timeout,
            headers=self.headers,
        ) as client:
            response = client.get(
                url,
                params=params,
            )
            response.raise_for_status()

            return (
                response.text,
                str(response.url),
            )

    def parse_html(
        self,
        html: str,
        *,
        page_url: str,
        region: str | None = None,
        include_date_links: bool = True,
        direct_files_only: bool = False,
        start_date: date | None = None,
        end_date: date | None = None,
        default_year: int | None = None,
        include_undated: bool | None = None,
    ) -> list[DiscoveredResource]:
        soup = BeautifulSoup(
            html,
            "lxml",
        )

        resources: list[DiscoveredResource] = []
        seen: set[str] = set()

        # Strict by default when a date filter is requested.
        if include_undated is None:
            include_undated = (
                start_date is None
                and end_date is None
            )

        for anchor in soup.find_all(
            "a",
            href=True,
        ):
            href = str(
                anchor.get("href") or ""
            ).strip()

            if (
                not href
                or href.startswith("#")
                or href.lower().startswith("javascript:")
                or href.lower().startswith("mailto:")
            ):
                continue

            absolute_url = urljoin(
                page_url,
                href,
            )

            suffix = (
                Path(urlparse(absolute_url).path)
                .suffix
                .lower()
            )

            is_direct_file = (
                suffix in DOWNLOAD_EXTENSIONS
            )

            publication_date, date_evidence = (
                extract_date_for_anchor(
                    anchor,
                    absolute_url,
                    default_year=default_year,
                )
            )

            label = anchor.get_text(
                " ",
                strip=True,
            )

            if not label and date_evidence:
                # Prefer concise date evidence instead of an empty label.
                label = date_evidence

            is_date_link = (
                include_date_links
                and publication_date is not None
            )

            if (
                direct_files_only
                and not is_direct_file
            ):
                continue

            if (
                not is_direct_file
                and not is_date_link
            ):
                continue

            if publication_date is None:
                if not include_undated:
                    continue
            else:
                if (
                    start_date
                    and publication_date < start_date
                ):
                    continue

                if (
                    end_date
                    and publication_date > end_date
                ):
                    continue

            if absolute_url in seen:
                continue

            seen.add(absolute_url)

            resources.append(
                DiscoveredResource(
                    url=absolute_url,
                    source_page_url=page_url,
                    label=label or None,
                    publication_date=publication_date,
                    region=region,
                    suspected_format=(
                        suspected_format_from_url(
                            absolute_url
                        )
                    ),
                    metadata={
                        "date_evidence": date_evidence,
                    },
                )
            )

        # Modern/current data first.
        resources.sort(
            key=lambda item: (
                item.publication_date is not None,
                item.publication_date or date.min,
                item.url,
            ),
            reverse=True,
        )

        return resources

    def discover(
        self,
        url: str,
        *,
        region: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = None,
    ) -> list[DiscoveredResource]:
        html, final_url = self.fetch_html(
            url
        )

        resources = self.parse_html(
            html,
            page_url=final_url,
            region=region,
            start_date=start_date,
            end_date=end_date,
        )

        if (
            limit is not None
            and limit > 0
        ):
            return resources[:limit]

        return resources
