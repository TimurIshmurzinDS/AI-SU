from __future__ import annotations

import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urljoin, urlparse

import httpx

from src.web_assets.discovery import (
    classify_mime,
    extension_from_url,
    filename_from_url,
    is_strict_data_asset,
)
from src.web_assets.models import DiscoveredAsset

ABSOLUTE_URL_RE = re.compile(r"https?://[^\\s\"'<>]+", re.IGNORECASE)

DOWNLOAD_WORDS = (
    "download", "publication", "dataset", "spreadsheet",
    "excel", "csv", "report", "outlook", "tracker",
)

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def normalize_url(raw: str, parent_url: str):
    value = unescape((raw or "").strip())
    if not value or value.startswith(("javascript:", "mailto:", "data:", "#")):
        return None
    result = urljoin(parent_url, value)
    parsed = urlparse(result)
    if parsed.scheme not in {"http", "https"}:
        return None
    return parsed._replace(fragment="").geturl()

def extract_candidate_strings(html: str):
    values = []
    values.extend(ABSOLUTE_URL_RE.findall(html))
    patterns = [
        r'href\s*=\s*["\']([^"\']+)["\']',
        r'action\s*=\s*["\']([^"\']+)["\']',
        r'data-[\w-]*(?:url|file|download)[\w-]*\s*=\s*["\']([^"\']+)["\']',
        r'"(?:url|file|download_url|downloadUrl|href)"\s*:\s*"([^"]+)"',
    ]
    for pattern in patterns:
        values.extend(re.findall(pattern, html, flags=re.IGNORECASE))
    return values

def looks_like_download_candidate(raw: str, context: str = ""):
    joined = (str(raw) + " " + str(context)).casefold()
    return any(word in joined for word in DOWNLOAD_WORDS) or any(
        ext in joined for ext in (
            ".pdf", ".csv", ".tsv", ".xlsx", ".xls",
            ".json", ".xml", ".geojson", ".zip", ".gpkg", ".txt",
        )
    )

def inspect_public_url(url: str):
    headers = {"User-Agent": "HydroDataPlatform/13.8A (+research data ingestion)"}
    timeout = httpx.Timeout(connect=8.0, read=20.0, write=20.0, pool=8.0)
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
        try:
            response = client.head(url)
            response.raise_for_status()
        except Exception:
            response = client.get(url)
            response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        return {
            "final_url": str(response.url),
            "content_type": content_type,
            "classified_type": classify_mime(content_type),
        }

def to_asset(*, policy, parent_url, child_url, discovery_method, classified_type=None, metadata=None):
    if not is_strict_data_asset(url=child_url, classified_type=classified_type):
        return None
    return DiscoveredAsset(
        source_name=policy.source_name,
        parent_url=parent_url,
        child_url=child_url,
        anchor_text="",
        filename_hint=filename_from_url(child_url),
        extension=extension_from_url(child_url),
        classified_type=classified_type,
        allowed_host=True,
        allowed_type=True,
        discovered_at=now_iso(),
        status="DISCOVERED",
        metadata={
            "discovery": discovery_method,
            **(metadata or {}),
        },
    )

def dedup_assets(assets):
    output = []
    seen = set()
    for asset in assets:
        if asset.child_url in seen:
            continue
        seen.add(asset.child_url)
        output.append(asset)
    return output
