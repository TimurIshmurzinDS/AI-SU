from __future__ import annotations

from datetime import datetime, timezone

from src.web_assets.ids import (
    stable_lineage_id,
)


def lineage_record(
    *,
    parent_url: str,
    child_asset_id: str,
    child_url: str,
    source_name: str,
    anchor_text: str,
) -> dict:
    return {
        "lineage_id":
        stable_lineage_id(
            parent_url=parent_url,
            child_asset_id=child_asset_id,
        ),

        "relation":
        "DISCOVERED_ASSET",

        "source_name":
        source_name,

        "parent_url":
        parent_url,

        "child_asset_id":
        child_asset_id,

        "child_url":
        child_url,

        "anchor_text":
        anchor_text,

        "created_at":
        datetime.now(
            timezone.utc
        ).isoformat(),
    }
