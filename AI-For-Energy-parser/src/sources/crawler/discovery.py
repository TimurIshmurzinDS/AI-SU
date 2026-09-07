from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from src.sources.crawler.urltools import (
    canonicalize_url,
    format_from_url,
    is_downloadable_url,
)


DOWNLOAD_LABEL_PATTERN = re.compile(
    r"\b("
    r"download|"
    r"скачать|"
    r"жүктеу|"
    r"dataset|"
    r"data|"
    r"publication|"
    r"report|"
    r"csv|"
    r"xlsx|"
    r"excel|"
    r"pdf"
    r")\b",
    flags=re.I,
)


@dataclass
class DiscoveredLink:
    url: str
    label: str | None
    kind: str
    suspected_format: str | None = None
    metadata: dict = field(
        default_factory=dict
    )


@dataclass
class HTMLDiscoveryResult:
    title: str | None
    page_links: list[DiscoveredLink]
    resources: list[DiscoveredLink]


def _safe_attr(
    value,
) -> str | None:
    if value is None:
        return None

    text = str(value).strip()
    return text or None


def discover_from_html(
    html: str,
    *,
    page_url: str,
) -> HTMLDiscoveryResult:
    soup = BeautifulSoup(
        html,
        "lxml",
    )

    title = (
        soup.title.get_text(
            " ",
            strip=True,
        )
        if soup.title
        else None
    )

    page_links = []
    resources = []

    seen_pages: set[str] = set()
    seen_resources: set[
        tuple[str, str]
    ] = set()

    for anchor in soup.find_all(
        "a",
        href=True,
    ):
        href = _safe_attr(
            anchor.get(
                "href"
            )
        )

        if not href:
            continue

        lowered = href.casefold()

        if (
            lowered.startswith("#")
            or lowered.startswith(
                "javascript:"
            )
            or lowered.startswith(
                "mailto:"
            )
            or lowered.startswith(
                "tel:"
            )
        ):
            continue

        url = canonicalize_url(
            href,
            base_url=page_url,
        )

        label = (
            anchor.get_text(
                " ",
                strip=True,
            )
            or None
        )

        if is_downloadable_url(
            url
        ):
            key = (
                url,
                "file",
            )

            if key not in seen_resources:
                seen_resources.add(
                    key
                )

                resources.append(
                    DiscoveredLink(
                        url=url,
                        label=label,
                        kind="file",
                        suspected_format=(
                            format_from_url(
                                url
                            )
                        ),
                        metadata={
                            "html_tag":
                            "a",
                        },
                    )
                )

            continue

        is_download_link = bool(
            label
            and DOWNLOAD_LABEL_PATTERN
            .search(
                label
            )
        )

        if is_download_link:
            key = (
                url,
                "download_link",
            )

            if key not in seen_resources:
                seen_resources.add(
                    key
                )

                resources.append(
                    DiscoveredLink(
                        url=url,
                        label=label,
                        kind="download_link",
                        metadata={
                            "html_tag":
                            "a",
                        },
                    )
                )

        if url not in seen_pages:
            seen_pages.add(
                url
            )

            page_links.append(
                DiscoveredLink(
                    url=url,
                    label=label,
                    kind="page",
                )
            )

    for image in soup.find_all(
        "img",
        src=True,
    ):
        src = _safe_attr(
            image.get(
                "src"
            )
        )

        if not src:
            continue

        url = canonicalize_url(
            src,
            base_url=page_url,
        )

        key = (
            url,
            "image",
        )

        if key in seen_resources:
            continue

        seen_resources.add(
            key
        )

        resources.append(
            DiscoveredLink(
                url=url,
                label=(
                    _safe_attr(
                        image.get(
                            "alt"
                        )
                    )
                ),
                kind="image",
                suspected_format=(
                    format_from_url(
                        url
                    )
                ),
                metadata={
                    "html_tag":
                    "img",
                },
            )
        )

    for frame in soup.find_all(
        [
            "iframe",
            "embed",
        ]
    ):
        src = _safe_attr(
            frame.get(
                "src"
            )
        )

        if not src:
            continue

        url = canonicalize_url(
            src,
            base_url=page_url,
        )

        key = (
            url,
            "embed",
        )

        if key in seen_resources:
            continue

        seen_resources.add(
            key
        )

        resources.append(
            DiscoveredLink(
                url=url,
                label=_safe_attr(
                    frame.get(
                        "title"
                    )
                ),
                kind="embed",
                suspected_format=(
                    format_from_url(
                        url
                    )
                ),
                metadata={
                    "html_tag":
                    frame.name,
                },
            )
        )

    return HTMLDiscoveryResult(
        title=title,
        page_links=page_links,
        resources=resources,
    )
