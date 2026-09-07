"""Small, defensive client for the internal QGIS WMS endpoint.

QGIS is a publication service in this project.  The browser never receives the
internal URL and this module deliberately exposes only the read-only WMS GET
operations needed by the map UI.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Iterable, Sequence
from urllib.parse import urlsplit
from xml.etree import ElementTree

import httpx


DEFAULT_WMS_URL = "http://localhost:8081/qgis-server/"
DEFAULT_WMS_VERSION = "1.3.0"

ALLOWED_REQUESTS = {
    "getcapabilities": "GetCapabilities",
    "getmap": "GetMap",
    "getfeatureinfo": "GetFeatureInfo",
    "getlegendgraphic": "GetLegendGraphic",
}

# These values affect request dispatch or resource limits and must never be
# ambiguous due to duplicate names with different casing.
SINGLE_VALUE_PARAMETERS = {
    "service",
    "request",
    "version",
    "width",
    "height",
}

MAX_QUERY_BYTES = 16 * 1024
MAX_QUERY_PARAMETERS = 64
MAX_PARAMETER_NAME_LENGTH = 128
MAX_PARAMETER_VALUE_LENGTH = 8 * 1024
MAX_IMAGE_DIMENSION = 4096
MAX_IMAGE_PIXELS = 16_777_216
MAX_CAPABILITIES_BYTES = 8 * 1024 * 1024
_VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
_POSITIVE_INTEGER_RE = re.compile(r"^[1-9][0-9]*$")


class QgisConfigurationError(RuntimeError):
    """The local QGIS gateway configuration is invalid."""


class WmsRequestError(ValueError):
    """A public WMS proxy request is invalid or unsafe."""


@dataclass(frozen=True)
class QgisSettings:
    internal_url: str
    wms_version: str


@dataclass(frozen=True)
class UpstreamResponse:
    content: bytes
    status_code: int
    content_type: str | None


def get_settings() -> QgisSettings:
    """Read and validate runtime settings without exposing them in errors."""

    internal_url = os.getenv("QGIS_WMS_INTERNAL_URL", DEFAULT_WMS_URL).strip()
    version = os.getenv("QGIS_WMS_VERSION", DEFAULT_WMS_VERSION).strip()
    parsed = urlsplit(internal_url)

    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise QgisConfigurationError("QGIS gateway configuration is invalid.")

    if not _VERSION_RE.fullmatch(version):
        raise QgisConfigurationError("QGIS WMS version is invalid.")

    return QgisSettings(internal_url=internal_url, wms_version=version)


def validate_wms_query(
    items: Sequence[tuple[str, str]] | Iterable[tuple[str, str]],
    *,
    raw_query_length: int | None = None,
) -> list[tuple[str, str]]:
    """Validate a public query and return safe parameters for the upstream.

    Keys are compared case-insensitively, while the original parameter casing
    and order are retained.  This keeps WMS interoperability without allowing
    conflicting control values.
    """

    pairs = list(items)
    if raw_query_length is not None and raw_query_length > MAX_QUERY_BYTES:
        raise WmsRequestError("WMS query is too large.")
    if len(pairs) > MAX_QUERY_PARAMETERS:
        raise WmsRequestError("WMS query has too many parameters.")

    grouped: dict[str, list[str]] = {}
    for key, value in pairs:
        normalized_key = key.casefold()
        if not key or len(key) > MAX_PARAMETER_NAME_LENGTH:
            raise WmsRequestError("WMS query contains an invalid parameter name.")
        if len(value) > MAX_PARAMETER_VALUE_LENGTH:
            raise WmsRequestError("WMS query contains an oversized parameter value.")
        grouped.setdefault(normalized_key, []).append(value)

    # MAP is never accepted from a public caller, regardless of casing or the
    # number of occurrences.  QGIS_PROJECT_FILE is controlled server-side.
    if "map" in grouped:
        raise WmsRequestError("The MAP parameter is not allowed.")

    duplicate_controls = sorted(
        name
        for name in SINGLE_VALUE_PARAMETERS
        if len(grouped.get(name, ())) > 1
    )
    if duplicate_controls:
        raise WmsRequestError("Duplicate WMS control parameters are not allowed.")

    service_values = grouped.get("service")
    if not service_values or service_values[0].strip().casefold() != "wms":
        raise WmsRequestError("SERVICE must be WMS.")

    request_values = grouped.get("request")
    request_name = request_values[0].strip().casefold() if request_values else ""
    if request_name not in ALLOWED_REQUESTS:
        raise WmsRequestError("Unsupported read-only WMS request.")

    dimensions: dict[str, int] = {}
    for name in ("width", "height"):
        values = grouped.get(name)
        if not values:
            continue
        raw_value = values[0].strip()
        if not _POSITIVE_INTEGER_RE.fullmatch(raw_value):
            raise WmsRequestError(f"{name.upper()} must be a positive integer.")
        value = int(raw_value)
        if value > MAX_IMAGE_DIMENSION:
            raise WmsRequestError(
                f"{name.upper()} exceeds the maximum image dimension."
            )
        dimensions[name] = value

    if (
        "width" in dimensions
        and "height" in dimensions
        and dimensions["width"] * dimensions["height"] > MAX_IMAGE_PIXELS
    ):
        raise WmsRequestError("Requested WMS image is too large.")

    return pairs


def _direct_child_text(element: ElementTree.Element, local_name: str) -> str | None:
    for child in element:
        if child.tag.rsplit("}", 1)[-1] != local_name:
            continue
        value = (child.text or "").strip()
        return value or None
    return None


def parse_capabilities(content: bytes, configured_version: str) -> tuple[str, list[dict[str, str]]]:
    """Extract named published layers from WMS 1.1/1.3 capabilities XML."""

    if not content or len(content) > MAX_CAPABILITIES_BYTES:
        raise ValueError("Capabilities response is empty or too large.")

    root = ElementTree.fromstring(content)
    root_name = root.tag.rsplit("}", 1)[-1]
    if root_name not in {"WMS_Capabilities", "WMT_MS_Capabilities"}:
        raise ValueError("Response is not a WMS capabilities document.")

    version = (root.attrib.get("version") or configured_version).strip()
    if not _VERSION_RE.fullmatch(version):
        version = configured_version
    layers: list[dict[str, str]] = []
    seen: set[str] = set()

    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] != "Layer":
            continue
        # A named group layer describes the project tree, not a selectable
        # publication layer. Expose only leaves to the frontend layer picker.
        if any(child.tag.rsplit("}", 1)[-1] == "Layer" for child in element):
            continue
        name = _direct_child_text(element, "Name")
        if not name or name in seen:
            continue
        title = _direct_child_text(element, "Title") or name
        layers.append({"name": name, "title": title})
        seen.add(name)

    return version, layers


def _capabilities_failure(version: str, error: str) -> dict[str, object]:
    return {
        "ok": False,
        "available": False,
        "service": "QGIS Server",
        "wms_version": version,
        "layers": [],
        "error": error,
    }


async def qgis_status(client: httpx.AsyncClient | None = None) -> dict[str, object]:
    """Probe QGIS safely; infrastructure failures become a stable status body."""

    fallback_version = os.getenv("QGIS_WMS_VERSION", DEFAULT_WMS_VERSION).strip()
    if not _VERSION_RE.fullmatch(fallback_version):
        fallback_version = DEFAULT_WMS_VERSION

    try:
        settings = get_settings()
    except QgisConfigurationError:
        return _capabilities_failure(
            fallback_version,
            "QGIS gateway configuration is invalid.",
        )

    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(8.0, connect=3.0),
            follow_redirects=False,
        )

    try:
        response = await client.get(
            settings.internal_url,
            params={
                "SERVICE": "WMS",
                "VERSION": settings.wms_version,
                "REQUEST": "GetCapabilities",
            },
            headers={"Accept": "application/xml,text/xml;q=0.9,*/*;q=0.1"},
        )
        if response.status_code < 200 or response.status_code >= 300:
            return _capabilities_failure(
                settings.wms_version,
                f"QGIS Server returned HTTP {response.status_code}.",
            )

        try:
            version, layers = parse_capabilities(
                response.content,
                settings.wms_version,
            )
        except (ElementTree.ParseError, ValueError):
            return _capabilities_failure(
                settings.wms_version,
                "QGIS Server returned invalid capabilities XML.",
            )

        return {
            "ok": True,
            "available": True,
            "service": "QGIS Server",
            "wms_version": version,
            "layers": layers,
            "error": None,
        }
    except httpx.TimeoutException:
        return _capabilities_failure(
            settings.wms_version,
            "QGIS Server health check timed out.",
        )
    except httpx.RequestError:
        return _capabilities_failure(
            settings.wms_version,
            "QGIS Server is unreachable.",
        )
    finally:
        if owns_client:
            await client.aclose()


async def proxy_wms(
    query: Sequence[tuple[str, str]],
    client: httpx.AsyncClient | None = None,
) -> UpstreamResponse:
    """Forward an already validated WMS query to the fixed internal service."""

    settings = get_settings()
    outgoing = list(query)
    if not any(key.casefold() == "version" for key, _ in outgoing):
        outgoing.append(("VERSION", settings.wms_version))

    owns_client = client is None
    if client is None:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=5.0),
            follow_redirects=False,
        )

    try:
        response = await client.get(
            settings.internal_url,
            params=outgoing,
            # Intentionally do not pass any browser headers.  In particular,
            # Authorization, Cookie, Forwarded and hop-by-hop headers stay out.
            headers={"Accept": "*/*"},
        )
        return UpstreamResponse(
            content=response.content,
            status_code=response.status_code,
            content_type=response.headers.get("content-type"),
        )
    finally:
        if owns_client:
            await client.aclose()
