from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from src.core.config import settings
from src.core.models import new_id
from src.sources.models import DownloadResult


CONTENT_TYPE_EXTENSIONS = {
    "application/pdf": ".pdf",
    "application/json": ".json",
    "application/xml": ".xml",
    "text/xml": ".xml",
    "text/html": ".html",
    "text/csv": ".csv",
    "text/plain": ".txt",
    "application/zip": ".zip",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel": ".xls",
    "image/png": ".png",
    "image/jpeg": ".jpg",
}


def _filename_from_content_disposition(value: str | None) -> str | None:
    if not value:
        return None

    # Supports common filename= and filename*=UTF-8'' forms.
    star = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", value, flags=re.I)
    if star:
        return unquote(star.group(1).strip().strip('"'))

    regular = re.search(r'filename\s*=\s*"([^"]+)"', value, flags=re.I)
    if regular:
        return regular.group(1).strip()

    regular = re.search(r"filename\s*=\s*([^;]+)", value, flags=re.I)
    if regular:
        return regular.group(1).strip().strip('"')

    return None


def _safe_filename(name: str) -> str:
    name = Path(unquote(name)).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = name.strip(" .") or "download"
    # Keep the complete temporary path below the conservative Windows limit.
    # The unique parent directory already prevents collisions.
    if len(name) > 120:
        suffix = Path(name).suffix[:16]
        stem_limit = max(1, 120 - len(suffix))
        name = f"{Path(name).stem[:stem_limit]}{suffix}"
    return name


class HTTPDownloader:
    def __init__(
        self,
        *,
        timeout: float = 60.0,
        user_agent: str = "HydroDataPlatform/0.1 (+research ingestion)",
        request_headers: dict[str, str] | None = None,
    ):
        self.timeout = timeout
        self.headers = {"User-Agent": user_agent, **(request_headers or {})}
        self.temp_root = settings.temp_dir / "downloads"
        self.temp_root.mkdir(parents=True, exist_ok=True)

    def download(self, url: str) -> DownloadResult:
        with httpx.Client(
            follow_redirects=True,
            timeout=self.timeout,
            headers=self.headers,
        ) as client:
            with client.stream("GET", url) as response:
                response.raise_for_status()

                content_type = (
                    response.headers
                    .get("content-type", "")
                    .split(";")[0]
                    .strip()
                    .lower()
                    or None
                )

                disposition_name = _filename_from_content_disposition(
                    response.headers.get("content-disposition")
                )

                url_name = Path(urlparse(str(response.url)).path).name

                filename = disposition_name or url_name or "download"
                filename = _safe_filename(filename)

                if not Path(filename).suffix and content_type in CONTENT_TYPE_EXTENSIONS:
                    filename += CONTENT_TYPE_EXTENSIONS[content_type]

                unique_dir = self.temp_root / new_id("download")
                unique_dir.mkdir(parents=True, exist_ok=True)
                local_path = unique_dir / filename

                size = 0
                with local_path.open("wb") as handle:
                    for chunk in response.iter_bytes():
                        handle.write(chunk)
                        size += len(chunk)

                return DownloadResult(
                    url=url,
                    final_url=str(response.url),
                    local_path=local_path,
                    filename=filename,
                    content_type=content_type,
                    size_bytes=size,
                    status_code=response.status_code,
                )
