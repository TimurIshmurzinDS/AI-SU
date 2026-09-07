from __future__ import annotations

import shutil
import time
from pathlib import Path

from src.core.enums import SourceOrigin
from src.ingestion.service import IngestionService
from src.sources.automatic.downloader import HTTPDownloader
from src.sources.models import DiscoveredResource


class AutomaticHarvester:
    def __init__(
        self,
        *,
        request_interval_seconds: float = 0.35,
    ):
        self.ingestion = IngestionService()
        self.downloader = HTTPDownloader()
        self.request_interval_seconds = request_interval_seconds

    def harvest(
        self,
        resources: list[DiscoveredResource],
        *,
        parse: bool = True,
    ) -> list[dict]:
        results = []

        for index, resource in enumerate(resources, start=1):
            download = None

            try:
                download = self.downloader.download(resource.url)

                if parse:
                    result = self.ingestion.ingest_and_parse(
                        download.local_path,
                        source_origin=SourceOrigin.AUTO_DOWNLOAD,
                        source_name=resource.metadata.get("connector") or "web",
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

                else:
                    asset = self.ingestion.ingest_local_file(
                        download.local_path,
                        source_origin=SourceOrigin.AUTO_DOWNLOAD,
                        source_name=resource.metadata.get("connector") or "web",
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
