from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from src.core.models import new_id
from src.sources.models import DiscoveredResource


class CrawlPolicy(BaseModel):
    allowed_domains: list[str] = Field(default_factory=list)
    allowed_path_prefixes: list[str] = Field(default_factory=list)

    max_depth: int = Field(default=1, ge=0, le=10)
    max_pages: int = Field(default=25, ge=1, le=5000)
    max_resources: int = Field(default=200, ge=1, le=20000)

    request_interval_seconds: float = Field(default=0.5, ge=0.0)
    timeout_seconds: float = Field(default=30.0, gt=0.0)

    respect_robots: bool = True

    include_seed_page: bool = True
    include_html_pages: bool = True
    include_download_links: bool = True

    user_agent: str = (
        "HydroDataPlatform/0.13 "
        "(research data ingestion; respectful crawler)"
    )


class CrawlVisit(BaseModel):
    url: str
    final_url: str | None = None
    depth: int
    status_code: int | None = None
    content_type: str | None = None
    title: str | None = None
    discovered_links: int = 0
    emitted_resources: int = 0
    robots_allowed: bool | None = None
    error: str | None = None


class CrawlRun(BaseModel):
    run_id: str = Field(
        default_factory=lambda: new_id("crawl")
    )

    source_name: str
    seed_urls: list[str]
    policy: CrawlPolicy

    started_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    finished_at: datetime | None = None

    visited: list[CrawlVisit] = Field(default_factory=list)
    resources: list[DiscoveredResource] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def pages_visited(self) -> int:
        return len(self.visited)

    @property
    def errors(self) -> int:
        return sum(
            visit.error is not None
            for visit in self.visited
        )
