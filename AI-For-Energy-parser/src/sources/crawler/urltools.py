from __future__ import annotations

from pathlib import PurePosixPath
from urllib.parse import (
    parse_qsl,
    quote,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)


TRACKING_QUERY_KEYS = {
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "yclid",
}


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
    ".webp",
    ".svg",
    ".tif",
    ".tiff",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
}


def canonicalize_url(
    url: str,
    *,
    base_url: str | None = None,
) -> str:
    absolute = (
        urljoin(
            base_url,
            url,
        )
        if base_url
        else url
    )

    parts = urlsplit(
        absolute.strip()
    )

    scheme = parts.scheme.casefold()

    hostname = (
        parts.hostname
        or ""
    ).casefold()

    if not scheme:
        scheme = "https"

    port = parts.port

    if (
        port is None
        or (
            scheme == "https"
            and port == 443
        )
        or (
            scheme == "http"
            and port == 80
        )
    ):
        netloc = hostname
    else:
        netloc = (
            f"{hostname}:{port}"
        )

    path = parts.path or "/"

    # Preserve case because some servers have case-sensitive paths.
    # Only normalize repeated slash artifacts.
    while "//" in path:
        path = path.replace(
            "//",
            "/",
        )

    query_items = []

    for key, value in parse_qsl(
        parts.query,
        keep_blank_values=True,
    ):
        lowered = key.casefold()

        if (
            lowered.startswith("utm_")
            or lowered
            in TRACKING_QUERY_KEYS
        ):
            continue

        query_items.append(
            (
                key,
                value,
            )
        )

    query_items.sort()

    return urlunsplit(
        (
            scheme,
            netloc,
            path,
            urlencode(
                query_items,
                doseq=True,
            ),
            "",
        )
    )


def host_of(
    url: str,
) -> str:
    return (
        urlsplit(url)
        .hostname
        or ""
    ).casefold()


def path_of(
    url: str,
) -> str:
    return (
        urlsplit(url)
        .path
        or "/"
    )


def extension_of(
    url: str,
) -> str:
    path = PurePosixPath(
        urlsplit(url).path
    )

    return (
        path.suffix
        or ""
    ).casefold()


def is_downloadable_url(
    url: str,
) -> bool:
    return (
        extension_of(url)
        in DOWNLOAD_EXTENSIONS
    )


def format_from_url(
    url: str,
) -> str | None:
    suffix = extension_of(
        url
    )

    if not suffix:
        return None

    return suffix.lstrip(".")
