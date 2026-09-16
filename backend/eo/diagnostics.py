"""Allowlisted EO diagnostics: inspect remote errors, never echo their text."""
from __future__ import annotations

import re

STAGES = frozenset({
    "CONFIG_CHECK", "STAC_SEARCH", "ASSET_RESOLUTION", "S3_AUTH_SETUP",
    "RASTERIO_OPEN_B03", "WINDOW_READ_B03",
    "RASTERIO_OPEN_B08", "WINDOW_READ_B08",
    "RASTERIO_OPEN_SCL", "WINDOW_READ_SCL",
})

SAFE_MESSAGES = {
    "EO_PROVIDER_DISABLED": "EO provider is disabled.",
    "S3_CREDENTIALS_MISSING": "CDSE S3 access/secret key pair is not configured.",
    "S3_CLIENT_DEPENDENCY_MISSING": "The server is missing boto3 for rasterio S3 authentication.",
    "S3_AUTHENTICATION_ERROR": "CDSE S3 authentication was rejected.",
    "S3_ACCESS_DENIED": "CDSE S3 denied access to the object.",
    "S3_ENDPOINT_ERROR": "CDSE S3 endpoint could not be reached.",
    "S3_OBJECT_NOT_FOUND": "The requested CDSE S3 object was not found.",
    "GDAL_JP2_DRIVER_MISSING": "GDAL has no usable JP2 read driver.",
    "RASTERIO_REMOTE_OPEN_ERROR": "Rasterio could not open the remote asset.",
    "RASTER_WINDOW_READ_ERROR": "Rasterio could not read the bounded window.",
    "ASSET_PATH_INVALID": "The STAC asset path is missing or not trusted.",
    "STAC_ERROR": "STAC discovery failed.",
    "CONFIGURATION_ERROR": "EO provider configuration is invalid.",
}


def sanitize_remote_error(exc: BaseException, stage: str) -> dict:
    """Classify using raw error internally; return only fixed safe strings.

    GDAL/httpx exceptions can contain credential-bearing URLs, signed query
    strings, Authorization headers or even environment values. None of their
    raw text is copied into the returned diagnostic payload.
    """
    stage = stage if stage in STAGES else "CONFIG_CHECK"
    raw = str(exc).casefold()
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if not isinstance(status, int) or not 100 <= status <= 599:
        status = None
    if stage == "CONFIG_CHECK":
        code = "EO_PROVIDER_DISABLED" if "provider_disabled" in raw else "CONFIGURATION_ERROR"
    elif stage == "STAC_SEARCH":
        code = "STAC_ERROR"
    elif stage == "S3_AUTH_SETUP" and "credentials_missing" in raw:
        code = "S3_CREDENTIALS_MISSING"
    elif stage == "S3_AUTH_SETUP" and "boto3_missing" in raw:
        code = "S3_CLIENT_DEPENDENCY_MISSING"
    elif stage == "ASSET_RESOLUTION":
        code = "ASSET_PATH_INVALID"
    elif "jp2openjpeg" in raw and any(token in raw for token in
            ("missing", "not available", "no such driver", "not recognized", "unsupported")):
        code = "GDAL_JP2_DRIVER_MISSING"
    elif any(token in raw for token in
             ("invalidaccesskeyid", "signaturedoesnotmatch", "invalidtoken",
              "invalid credentials", "authenticationfailed")) or status == 401:
        code = "S3_AUTHENTICATION_ERROR"
    elif "accessdenied" in raw or status == 403 or "access denied" in raw:
        code = "S3_ACCESS_DENIED"
    elif any(token in raw for token in ("nosuchkey", "not found", "404")) or status == 404:
        code = "S3_OBJECT_NOT_FOUND"
    elif any(token in raw for token in
             ("could not resolve", "name or service not known", "connection refused",
              "connecterror", "endpointconnectionerror", "timed out")):
        code = "S3_ENDPOINT_ERROR" if stage != "STAC_SEARCH" else "STAC_ERROR"
    elif stage.startswith("WINDOW_READ_"):
        code = "RASTER_WINDOW_READ_ERROR"
    elif stage.startswith("RASTERIO_OPEN_"):
        code = "RASTERIO_REMOTE_OPEN_ERROR"
    else:
        code = "CONFIGURATION_ERROR"
    error_type = re.sub(r"[^A-Za-z0-9_]", "", type(exc).__name__)[:64] or "Exception"
    diagnostic = {"success": False, "stage": stage, "error_type": error_type,
                  "error_code": code, "message": SAFE_MESSAGES[code]}
    if status is not None:
        diagnostic["http_status"] = status
    return diagnostic
