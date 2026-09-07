from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WebAssetPolicy:
    source_name: str
    page_url: str
    allowed_hosts: tuple[str, ...]
    allowed_extensions: tuple[str, ...]
    allowed_mime_prefixes: tuple[str, ...]
    max_download_bytes: int
    max_assets_per_run: int


COMMON_EXTENSIONS = (
    ".pdf",
    ".csv",
    ".tsv",
    ".xlsx",
    ".xls",
    ".json",
    ".xml",
    ".geojson",
    ".zip",
    ".gpkg",
    ".txt",
)

POLICIES = {
    "kegoc":
    WebAssetPolicy(
        source_name="kegoc",
        page_url=(
            "https://www.kegoc.kz/ru/electric-power/"
            "elektroenergetika-kazakhstana/"
        ),
        allowed_hosts=(
            "kegoc.kz",
            "www.kegoc.kz",
        ),
        allowed_extensions=COMMON_EXTENSIONS,
        allowed_mime_prefixes=(
            "application/pdf",
            "text/csv",
            "text/plain",
            "application/json",
            "application/xml",
            "text/xml",
            "application/zip",
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument",
        ),
        max_download_bytes=150 * 1024 * 1024,
        max_assets_per_run=100,
    ),

    "gem-hydropower":
    WebAssetPolicy(
        source_name="gem-hydropower",
        page_url=(
            "https://globalenergymonitor.org/projects/"
            "global-hydropower-tracker/"
        ),
        allowed_hosts=(
            "globalenergymonitor.org",
            "www.globalenergymonitor.org",
            "docs.google.com",
            "drive.google.com",
            "storage.googleapis.com",
        ),
        allowed_extensions=COMMON_EXTENSIONS,
        allowed_mime_prefixes=(
            "application/pdf",
            "text/csv",
            "text/plain",
            "application/json",
            "application/xml",
            "text/xml",
            "application/zip",
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument",
        ),
        max_download_bytes=500 * 1024 * 1024,
        max_assets_per_run=150,
    ),

    "iha-outlook-2025":
    WebAssetPolicy(
        source_name="iha-outlook-2025",
        page_url=(
            "https://www.hydropower.org/publications/"
            "2025-world-hydropower-outlook"
        ),
        allowed_hosts=(
            "hydropower.org",
            "www.hydropower.org",
            "assets-global.website-files.com",
            "cdn.prod.website-files.com",
        ),
        allowed_extensions=COMMON_EXTENSIONS,
        allowed_mime_prefixes=(
            "application/pdf",
            "text/csv",
            "text/plain",
            "application/json",
            "application/xml",
            "text/xml",
            "application/zip",
            "application/vnd.ms-excel",
            "application/vnd.openxmlformats-officedocument",
        ),
        max_download_bytes=500 * 1024 * 1024,
        max_assets_per_run=100,
    ),
}


def get_policy(
    source_name: str,
) -> WebAssetPolicy:
    return POLICIES[
        source_name
    ]
