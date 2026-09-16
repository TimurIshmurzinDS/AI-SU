"""Scoped rasterio credentials for CDSE S3, never GDAL options or logs."""
from __future__ import annotations


def cdse_raster_env(options: dict[str, str]):
    import rasterio
    from rasterio.session import AWSSession

    access_key = options.get("AWS_ACCESS_KEY_ID")
    secret_key = options.get("AWS_SECRET_ACCESS_KEY")
    if not access_key or not secret_key:
        raise RuntimeError("CDSE_S3_CREDENTIALS_MISSING")
    try:
        session = AWSSession(
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=options.get("AWS_REGION", "default"),
            endpoint_url="https://eodata.dataspace.copernicus.eu",
        )
    except AttributeError as exc:
        # rasterio imports boto3 optionally and otherwise fails on Session().
        raise RuntimeError("CDSE_BOTO3_MISSING") from exc
    return rasterio.Env(
        session=session,
        GDAL_HTTP_TIMEOUT="25",
        GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
        AWS_HTTPS="YES",
        AWS_VIRTUAL_HOSTING="FALSE",
    )
