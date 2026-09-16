from __future__ import annotations

import shutil
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from src.core.enums import SourceOrigin
from src.ingestion.service import IngestionService
from src.sources.automatic.downloader import HTTPDownloader
from src.sources.models import DiscoveredResource
from src.storage.catalog import AssetCatalog


def _normalized_url(value: str | None) -> str:
    if not value:
        return ""
    parsed = urlsplit(value.strip())
    return urlunsplit(
        (
            parsed.scheme.casefold(),
            parsed.netloc.casefold(),
            parsed.path,
            parsed.query,
            "",
        )
    )


class AutomaticHarvester:
    def __init__(
        self,
        *,
        request_interval_seconds: float = 0.35,
    ):
        self.ingestion = IngestionService()
        self.downloader = HTTPDownloader()
        self.request_interval_seconds = request_interval_seconds
        self.known_source_urls = {
            (
                str(asset.source_name or "").casefold().strip(),
                _normalized_url(asset.source_url),
            ): asset.asset_id
            for asset in AssetCatalog().iter_assets()
            if asset.source_url
        }

    def harvest(
        self,
        resources: list[DiscoveredResource],
        *,
        parse: bool = True,
    ) -> list[dict]:
        results = []

        for index, resource in enumerate(resources, start=1):
            download = None

            source_name = resource.metadata.get("connector") or "web"
            known_asset_id = self.known_source_urls.get(
                (str(source_name).casefold().strip(), _normalized_url(resource.url))
            )
            if known_asset_id:
                results.append(
                    {
                        "url": resource.url,
                        "status": "already_known",
                        "asset_id": known_asset_id,
                        "format": resource.suspected_format,
                        "publication_date": (
                            resource.publication_date.isoformat()
                            if resource.publication_date
                            else None
                        ),
                        "region": resource.region,
                        "error": None,
                    }
                )
                continue

            try:
                download = self.downloader.download(resource.url)

                if parse:
                    result = self.ingestion.ingest_and_parse(
                        download.local_path,
                        source_origin=SourceOrigin.AUTO_DOWNLOAD,
                        source_name=source_name,
                        region_hint=resource.region,
                        source_url=download.final_url,
                        publication_date=resource.publication_date,
                        extra_metadata={
                            "source_page_url": resource.source_page_url,
                            "resource_label": resource.label,
                            "discovery_metadata": resource.metadata,
                            "download_content_type": download.content_type,
                        },
                    )

                    results.append(
                        {
                            "url": resource.url,
                            "status": "parsed",
                            "asset_id": result["asset"].asset_id,
                            "format": result["asset"].detected_format.value,
                            "parser": result["document"].parser_name,
                            "publication_date": (
                                resource.publication_date.isoformat()
                                if resource.publication_date
                                else None
                            ),
                            "region": resource.region,
                            "valid": result["validation"].valid,
                            "error": None,
                        }
                    )
                    self.known_source_urls[
                        (str(source_name).casefold().strip(), _normalized_url(resource.url))
                    ] = result["asset"].asset_id

                else:
                    asset = self.ingestion.ingest_local_file(
                        download.local_path,
                        source_origin=SourceOrigin.AUTO_DOWNLOAD,
                        source_name=source_name,
                        region_hint=resource.region,
                        source_url=download.final_url,
                        publication_date=resource.publication_date,
                        extra_metadata={
                            "source_page_url": resource.source_page_url,
                            "resource_label": resource.label,
                            "discovery_metadata": resource.metadata,
                            "download_content_type": download.content_type,
                        },
                    )

                    results.append(
                        {
                            "url": resource.url,
                            "status": "ingested",
                            "asset_id": asset.asset_id,
                            "format": asset.detected_format.value,
                            "publication_date": (
                                resource.publication_date.isoformat()
                                if resource.publication_date
                                else None
                            ),
                            "region": resource.region,
                            "error": None,
                        }
                    )
                    self.known_source_urls[
                        (str(source_name).casefold().strip(), _normalized_url(resource.url))
                    ] = asset.asset_id

            except Exception as exc:
                results.append(
                    {
                        "url": resource.url,
                        "status": "failed",
                        "publication_date": (
                            resource.publication_date.isoformat()
                            if resource.publication_date
                            else None
                        ),
                        "region": resource.region,
                        "error": str(exc),
                    }
                )

            finally:
                if download is not None:
                    try:
                        shutil.rmtree(download.local_path.parent, ignore_errors=True)
                    except Exception:
                        pass

            if (
                self.request_interval_seconds > 0
                and index < len(resources)
            ):
                time.sleep(self.request_interval_seconds)

        return results
