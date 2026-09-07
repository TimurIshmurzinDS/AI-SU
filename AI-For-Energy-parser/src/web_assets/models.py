from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


AssetStatus = Literal[
    "DISCOVERED",
    "PLANNED",
    "DOWNLOADED",
    "REUSED_URL",
    "REUSED_CONTENT",
    "PARSED",
    "PARSER_BRIDGE_UNAVAILABLE",
    "PARSE_FAILED",
    "REJECTED",
]


class DiscoveredAsset(BaseModel):
    source_name: str
    parent_url: str
    child_url: str
    anchor_text: str = ""

    filename_hint: str | None = None
    extension: str | None = None
    classified_type: str | None = None

    allowed_host: bool = False
    allowed_type: bool = False

    discovered_at: str

    status: AssetStatus = "DISCOVERED"

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class StoredAsset(BaseModel):
    asset_id: str
    source_name: str

    parent_url: str
    child_url: str

    filename: str
    extension: str | None = None
    mime_type: str | None = None

    sha256: str
    bytes: int

    bronze_path: str

    downloaded_at: str

    status: AssetStatus

    parser_name: str | None = None
    extracted_path: str | None = None

    duplicate_of_asset_id: str | None = None

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )


class AssetRunSummary(BaseModel):
    mode: str

    discovered: int = 0
    eligible: int = 0
    rejected: int = 0

    planned_downloads: int = 0

    downloaded: int = 0
    reused_url: int = 0
    reused_content: int = 0

    parsed: int = 0
    parser_bridge_unavailable: int = 0
    parse_failed: int = 0

    zip_members_discovered: int = 0
    zip_members_extracted: int = 0
    zip_members_rejected: int = 0

    state_written: bool = False
