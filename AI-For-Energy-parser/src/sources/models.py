from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field


class DiscoveredResource(BaseModel):
    url: str
    source_page_url: str | None = None
    label: str | None = None
    publication_date: date | None = None
    region: str | None = None
    suspected_format: str | None = None
    metadata: dict = Field(default_factory=dict)


class DownloadResult(BaseModel):
    url: str
    final_url: str
    local_path: Path
    filename: str
    content_type: str | None = None
    size_bytes: int
    status_code: int
