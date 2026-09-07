from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.web_refresh.models import SnapshotRecord


SOURCE_URLS = {
    "kegoc":
    "https://www.kegoc.kz/ru/electric-power/elektroenergetika-kazakhstana/",

    "gem-hydropower":
    "https://globalenergymonitor.org/projects/global-hydropower-tracker",

    "iha-outlook-2025":
    "https://www.hydropower.org/publications/2025-world-hydropower-outlook",
}


class WebSnapshotManager:
    def __init__(
        self,
        root: str | Path = "storage/bronze/web",
    ):
        self.root = Path(
            root
        )

    def fetch(
        self,
        source_name: str,
    ) -> SnapshotRecord:
        url = SOURCE_URLS[
            source_name
        ]

        headers = {
            "User-Agent":
            "HydroDataPlatform/13.5 (+research data ingestion)",
        }

        with httpx.Client(
            timeout=45.0,
            follow_redirects=True,
            headers=headers,
        ) as client:
            response = client.get(
                url
            )

            response.raise_for_status()

        content = response.content

        digest = hashlib.sha256(
            content
        ).hexdigest()

        source_dir = (
            self.root
            / source_name
        )

        source_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        html_path = (
            source_dir
            / (
                digest
                + ".html"
            )
        )

        changed = (
            not html_path.exists()
        )

        if changed:
            html_path.write_bytes(
                content
            )

        retrieved_at = (
            datetime.now(
                timezone.utc
            )
            .isoformat()
        )

        manifest_path = (
            source_dir
            / "snapshots.jsonl"
        )

        record = {
            "source_name":
            source_name,

            "source_url":
            str(
                response.url
            ),

            "sha256":
            digest,

            "path":
            str(
                html_path
            ),

            "retrieved_at":
            retrieved_at,

            "bytes":
            len(
                content
            ),

            "changed":
            changed,

            "status_code":
            response.status_code,
        }

        with manifest_path.open(
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                )
                + "\n"
            )

        return SnapshotRecord(
            source_name=source_name,
            source_url=str(
                response.url
            ),
            sha256=digest,
            path=str(
                html_path
            ),
            retrieved_at=retrieved_at,
            bytes=len(
                content
            ),
            changed=changed,
        )
