"""Server-only Copernicus Data Space configuration. Never serialize secrets."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class EOConfig:
    enabled: bool
    provider: str
    stac_url: str
    s3_endpoint: str
    access_key: str | None = field(repr=False)
    secret_key: str | None = field(repr=False)

    @property
    def credentials_configured(self) -> bool:
        return bool(self.access_key and self.secret_key)

    def rasterio_options(self) -> dict[str, str]:
        if not self.credentials_configured:
            raise RuntimeError("CDSE_S3_CREDENTIALS_MISSING")
        return {
            "AWS_ACCESS_KEY_ID": self.access_key or "",
            "AWS_SECRET_ACCESS_KEY": self.secret_key or "",
            "AWS_S3_ENDPOINT": self.s3_endpoint,
            "AWS_HTTPS": "YES",
            "AWS_VIRTUAL_HOSTING": "FALSE",
            "AWS_REGION": "default",
            "GDAL_HTTP_CONNECTTIMEOUT": "10",
            "GDAL_HTTP_TIMEOUT": "60",
            "GDAL_HTTP_MAX_RETRY": "2",
            "GDAL_HTTP_RETRY_DELAY": "1",
        }


def load_eo_config() -> EOConfig:
    enabled_raw = os.getenv("EO_PROVIDER_ENABLED")
    if enabled_raw is None:
        enabled_raw = os.getenv("EO_COPERNICUS_ENABLED", "false")
    enabled = enabled_raw.strip().casefold() in {"1", "true", "yes", "on"}
    provider = os.getenv("EO_PROVIDER", "copernicus_stac").strip().casefold()
    stac_url = os.getenv("CDSE_STAC_URL", "https://stac.dataspace.copernicus.eu/v1").rstrip("/")
    endpoint = os.getenv("CDSE_S3_ENDPOINT", "eodata.dataspace.copernicus.eu").strip()
    if provider != "copernicus_stac":
        raise ValueError("UNSUPPORTED_EO_PROVIDER")
    if stac_url != "https://stac.dataspace.copernicus.eu/v1":
        raise ValueError("UNTRUSTED_STAC_ENDPOINT")
    if endpoint != "eodata.dataspace.copernicus.eu":
        raise ValueError("UNTRUSTED_CDSE_S3_ENDPOINT")
    return EOConfig(enabled, provider, stac_url, endpoint,
                    os.getenv("CDSE_S3_ACCESS_KEY") or None,
                    os.getenv("CDSE_S3_SECRET_KEY") or None)
