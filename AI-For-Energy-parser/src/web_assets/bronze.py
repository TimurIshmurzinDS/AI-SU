from __future__ import annotations

import hashlib
import mimetypes
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import (
    unquote,
    urlparse,
)

import httpx

from src.web_assets.ids import (
    stable_asset_id,
)
from src.web_assets.models import (
    DiscoveredAsset,
    StoredAsset,
)
from src.web_assets.policies import (
    WebAssetPolicy,
)


def sanitize_filename(
    name: str,
) -> str:
    safe = []

    for char in name:
        if (
            char.isalnum()
            or char
            in {
                ".",
                "-",
                "_",
                " ",
                "(",
                ")",
            }
        ):
            safe.append(
                char
            )
        else:
            safe.append(
                "_"
            )

    result = "".join(
        safe
    ).strip()

    return (
        result
        or "asset"
    )


def filename_from_headers_or_url(
    *,
    response: httpx.Response,
    asset: DiscoveredAsset,
) -> str:
    disposition = (
        response.headers.get(
            "content-disposition",
            ""
        )
    )

    marker = "filename="

    if marker in disposition.lower():
        raw = disposition.split(
            marker,
            1,
        )[
            1
        ].strip().strip(
            '"'
        ).strip(
            "'"
        )

        if raw:
            return sanitize_filename(
                unquote(
                    raw
                )
            )

    if asset.filename_hint:
        return sanitize_filename(
            asset.filename_hint
        )

    path_name = Path(
        unquote(
            urlparse(
                str(
                    response.url
                )
            ).path
        )
    ).name

    if path_name:
        return sanitize_filename(
            path_name
        )

    content_type = (
        response.headers.get(
            "content-type",
            ""
        )
        .split(
            ";",
            1,
        )[
            0
        ]
        .strip()
    )

    suffix = (
        mimetypes.guess_extension(
            content_type
        )
        or ""
    )

    return (
        "asset"
        + suffix
    )


class WebBronzeAssetStore:
    def __init__(
        self,
        root: str | Path = (
            "storage/bronze/web_assets"
        ),
    ):
        self.root = Path(
            root
        )

    def download(
        self,
        *,
        asset: DiscoveredAsset,
        policy: WebAssetPolicy,
    ) -> StoredAsset:
        headers = {
            "User-Agent":
            "HydroDataPlatform/13.7 (+research data ingestion)",
        }

        max_bytes = (
            policy.max_download_bytes
        )

        with httpx.Client(
            timeout=httpx.Timeout(
                90.0
            ),
            follow_redirects=True,
            headers=headers,
        ) as client:
            with client.stream(
                "GET",
                asset.child_url,
            ) as response:
                response.raise_for_status()

                content_type = (
                    response.headers.get(
                        "content-type",
                        ""
                    )
                    .split(
                        ";",
                        1,
                    )[
                        0
                    ]
                    .strip()
                )

                content_length = (
                    response.headers.get(
                        "content-length"
                    )
                )

                if (
                    content_length
                    and int(
                        content_length
                    )
                    > max_bytes
                ):
                    raise RuntimeError(
                        "Asset exceeds policy max_download_bytes"
                    )

                chunks = []
                size = 0
                hasher = (
                    hashlib.sha256()
                )

                for chunk in (
                    response.iter_bytes()
                ):
                    size += len(
                        chunk
                    )

                    if (
                        size
                        > max_bytes
                    ):
                        raise RuntimeError(
                            "Streaming asset exceeded policy max_download_bytes"
                        )

                    hasher.update(
                        chunk
                    )

                    chunks.append(
                        chunk
                    )

                content = b"".join(
                    chunks
                )

                digest = (
                    hasher.hexdigest()
                )

                filename = (
                    filename_from_headers_or_url(
                        response=response,
                        asset=asset,
                    )
                )

        suffix = (
            Path(
                filename
            ).suffix.lower()
            or asset.extension
            or ""
        )

        content_dir = (
            self.root
            / digest[
                :2
            ]
            / digest
        )

        content_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        bronze_path = (
            content_dir
            / filename
        )

        if not bronze_path.exists():
            bronze_path.write_bytes(
                content
            )

        aid = stable_asset_id(
            source_name=(
                asset.source_name
            ),
            child_url=(
                asset.child_url
            ),
            sha256=digest,
        )

        return StoredAsset(
            asset_id=aid,
            source_name=(
                asset.source_name
            ),
            parent_url=(
                asset.parent_url
            ),
            child_url=(
                asset.child_url
            ),
            filename=filename,
            extension=(
                suffix
                if suffix
                else None
            ),
            mime_type=(
                content_type
                if content_type
                else None
            ),
            sha256=digest,
            bytes=size,
            bronze_path=str(
                bronze_path
            ),
            downloaded_at=(
                datetime.now(
                    timezone.utc
                )
                .isoformat()
            ),
            status="DOWNLOADED",
            metadata={
                "immutable_bronze":
                True,
            },
        )
