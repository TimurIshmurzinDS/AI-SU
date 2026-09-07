from __future__ import annotations

import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlparse

import httpx

from src.web_assets.models import DiscoveredAsset
from src.web_assets.policies import WebAssetPolicy


BINARY_EXTENSIONS_RE = re.compile(
    r"""https?://[^\s"'<>]+?\.(?:pdf|csv|tsv|xlsx|xls|json|xml|geojson|zip|gpkg|txt)(?:\?[^\s"'<>]*)?""",
    re.IGNORECASE,
)


class _LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.forms = []
        self.data_urls = []
        self._current_href = None
        self._text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag.lower() == "a":
            href = attrs.get("href")
            if href:
                self._current_href = href
                self._text = []

        if tag.lower() == "form":
            action = attrs.get("action")
            if action:
                self.forms.append(action)

        for key, value in attrs.items():
            if not isinstance(value, str):
                continue

            key_lower = key.casefold()

            if any(token in key_lower for token in ("url", "href", "download", "file", "src")):
                if "http://" in value or "https://" in value or value.startswith("/"):
                    self.data_urls.append(value)

    def handle_data(self, data):
        if self._current_href:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._current_href:
            self.links.append(
                (self._current_href, " ".join(self._text).strip())
            )
            self._current_href = None
            self._text = []


def normalize_host(host: str | None) -> str:
    return (host or "").lower().rstrip(".")


def extension_from_url(url: str) -> str | None:
    path = unquote(urlparse(url).path)
    suffix = PurePosixPath(path).suffix.lower()
    return suffix if suffix else None


def filename_from_url(url: str) -> str | None:
    path = unquote(urlparse(url).path)
    name = PurePosixPath(path).name
    return name if name else None


def classify_type(extension: str | None) -> str | None:
    mapping = {
        ".pdf": "pdf",
        ".csv": "csv",
        ".tsv": "tsv",
        ".xlsx": "excel",
        ".xls": "excel",
        ".json": "json",
        ".xml": "xml",
        ".geojson": "geojson",
        ".zip": "zip",
        ".gpkg": "gis",
        ".txt": "text",
        ".png": "image",
        ".jpg": "image",
        ".jpeg": "image",
        ".webp": "image",
    }
    return mapping.get(extension)


def classify_mime(content_type: str | None) -> str | None:
    mime = (content_type or "").split(";", 1)[0].strip().lower()

    if not mime:
        return None
    if mime == "application/pdf":
        return "pdf"
    if mime in {"text/csv", "application/csv"}:
        return "csv"
    if mime in {"application/json", "application/geo+json"}:
        return "geojson" if mime == "application/geo+json" else "json"
    if mime in {"application/xml", "text/xml"}:
        return "xml"
    if mime in {"application/zip", "application/x-zip-compressed"}:
        return "zip"
    if "spreadsheetml" in mime or "ms-excel" in mime:
        return "excel"
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("text/plain"):
        return "text"
    if mime.startswith("text/html"):
        return "html"
    if mime == "application/octet-stream":
        return "binary"
    return None


NOISE_PATH_TOKENS = (
    "/favicon/",
    "/favicons/",
    "/themes/",
    "/theme/",
    "/icons/",
    "/logo",
    "/logos/",
    "/profile/",
    "/profiles/",
    "/styles/",
    "/style/",
    "/css/",
    "/js/",
)

NOISE_FILENAMES = {"manifest.json", "site.webmanifest"}

def is_noise_asset_url(url: str) -> bool:
    parsed = urlparse(url)
    path = unquote(parsed.path).casefold()
    filename = PurePosixPath(path).name
    if filename in NOISE_FILENAMES:
        return True
    if any(token in path for token in NOISE_PATH_TOKENS):
        return True
    lowered = url.casefold()
    if ",https:/" in lowered or ",http:/" in lowered:
        return True
    return False


STRICT_DATA_EXTENSIONS = {
    ".pdf", ".csv", ".tsv", ".xlsx", ".xls",
    ".json", ".xml", ".geojson", ".zip", ".gpkg", ".txt",
}

STRICT_DATA_MIME_TYPES = {
    "pdf", "csv", "excel", "json", "xml",
    "geojson", "zip", "gis", "text",
}

def is_strict_data_asset(*, url: str, classified_type: str | None = None) -> bool:
    extension = extension_from_url(url)
    if extension in STRICT_DATA_EXTENSIONS:
        return True
    return classified_type in STRICT_DATA_MIME_TYPES


class WebAssetDiscovery:
    def __init__(self, *, max_depth: int = 2):
        self.max_depth = max_depth

    @staticmethod
    def _client():
        return httpx.Client(
            timeout=httpx.Timeout(
                connect=8.0,
                read=20.0,
                write=20.0,
                pool=8.0,
            ),
            follow_redirects=True,
            headers={
                "User-Agent":
                "HydroDataPlatform/13.7.2 (+research data ingestion)",
            },
        )

    def fetch_html(
        self,
        policy: WebAssetPolicy,
        url: str | None = None,
    ) -> tuple[str, str]:
        target = url or policy.page_url

        with self._client() as client:
            response = client.get(target)
            response.raise_for_status()

        return response.text, str(response.url)

    def inspect_url(self, url: str) -> dict:
        with self._client() as client:
            try:
                response = client.head(url)
                if response.status_code >= 400:
                    raise RuntimeError(f"HEAD {response.status_code}")

                content_type = response.headers.get("content-type", "")
                content_length = response.headers.get("content-length")

                return {
                    "final_url": str(response.url),
                    "content_type": content_type,
                    "classified_type": classify_mime(content_type),
                    "content_length": (
                        int(content_length)
                        if content_length and content_length.isdigit()
                        else None
                    ),
                }
            except Exception:
                with client.stream("GET", url) as response:
                    response.raise_for_status()
                    content_type = response.headers.get("content-type", "")
                    content_length = response.headers.get("content-length")
                    return {
                        "final_url": str(response.url),
                        "content_type": content_type,
                        "classified_type": classify_mime(content_type),
                        "content_length": (
                            int(content_length)
                            if content_length and content_length.isdigit()
                            else None
                        ),
                    }

    @staticmethod
    def _candidate_urls(*, html: str, parser: _LinkParser, parent_url: str):
        candidates = []

        for href, anchor in parser.links:
            candidates.append((urljoin(parent_url, href), anchor, "anchor"))

        for action in parser.forms:
            candidates.append((urljoin(parent_url, action), "", "form"))

        for value in parser.data_urls:
            candidates.append((urljoin(parent_url, value), "", "data_attribute"))

        for match in BINARY_EXTENSIONS_RE.findall(html):
            candidates.append((match, "", "embedded_url"))

        return candidates

    def _discover_page(
        self,
        *,
        policy: WebAssetPolicy,
        page_url: str,
        depth: int,
        seen_pages: set[str],
        seen_links: set[str],
    ) -> list[DiscoveredAsset]:
        if page_url in seen_pages:
            return []

        seen_pages.add(page_url)

        html, final_parent_url = self.fetch_html(policy, page_url)

        parser = _LinkParser()
        parser.feed(html)

        now = datetime.now(timezone.utc).isoformat()
        output = []

        allowed_hosts = {
            normalize_host(value)
            for value in policy.allowed_hosts
        }

        for child_url, anchor, discovery_method in self._candidate_urls(
            html=html,
            parser=parser,
            parent_url=final_parent_url,
        ):
            parsed = urlparse(child_url)

            if parsed.scheme not in {"http", "https"}:
                continue

            child_url = parsed._replace(fragment="").geturl()

            if child_url in seen_links:
                continue

            seen_links.add(child_url)

            host = normalize_host(parsed.hostname)

            if host not in allowed_hosts:
                continue

            if is_noise_asset_url(child_url):
                continue

            extension = extension_from_url(child_url)
            ext_type = classify_type(extension)

            if extension and extension in policy.allowed_extensions:
                output.append(
                    DiscoveredAsset(
                        source_name=policy.source_name,
                        parent_url=final_parent_url,
                        child_url=child_url,
                        anchor_text=anchor,
                        filename_hint=filename_from_url(child_url),
                        extension=extension,
                        classified_type=ext_type,
                        allowed_host=True,
                        allowed_type=True,
                        discovered_at=now,
                        status="DISCOVERED",
                        metadata={
                            "host": host,
                            "discovery": discovery_method,
                            "depth": depth,
                        },
                    )
                )
                continue

            lower_anchor = (anchor or "").casefold()

            discovery_hint = (
                discovery_method in {"form", "data_attribute"}
                or any(
                    token in lower_anchor
                    for token in (
                        "download",
                        "dataset",
                        "data",
                        "excel",
                        "csv",
                        "pdf",
                        "report",
                        "tracker",
                        "publication",
                        "outlook",
                    )
                )
            )

            if not discovery_hint:
                continue

            try:
                inspected = self.inspect_url(child_url)
            except Exception:
                continue

            final_url = inspected["final_url"]
            mime_type = inspected["classified_type"]

            if mime_type == "html":
                if depth < self.max_depth:
                    try:
                        output.extend(
                            self._discover_page(
                                policy=policy,
                                page_url=final_url,
                                depth=depth + 1,
                                seen_pages=seen_pages,
                                seen_links=seen_links,
                            )
                        )
                    except Exception:
                        pass
                continue

            final_extension = extension_from_url(final_url)

            allowed_type = (
                mime_type in {
                    "pdf",
                    "csv",
                    "excel",
                    "json",
                    "xml",
                    "geojson",
                    "zip",
                    "gis",
                    "text",
                }
                or (
                    mime_type == "binary"
                    and final_extension in policy.allowed_extensions
                )
            )

            if not allowed_type:
                continue

            if not is_strict_data_asset(
                url=final_url,
                classified_type=mime_type,
            ):
                continue

            output.append(
                DiscoveredAsset(
                    source_name=policy.source_name,
                    parent_url=final_parent_url,
                    child_url=final_url,
                    anchor_text=anchor,
                    filename_hint=filename_from_url(final_url),
                    extension=final_extension,
                    classified_type=mime_type,
                    allowed_host=True,
                    allowed_type=True,
                    discovered_at=now,
                    status="DISCOVERED",
                    metadata={
                        "host": host,
                        "discovery": discovery_method + "_mime",
                        "depth": depth,
                        "probed_content_type": inspected.get("content_type"),
                    },
                )
            )

        return output

    def discover(self, policy: WebAssetPolicy) -> list[DiscoveredAsset]:
        return self._discover_page(
            policy=policy,
            page_url=policy.page_url,
            depth=0,
            seen_pages=set(),
            seen_links=set(),
        )
