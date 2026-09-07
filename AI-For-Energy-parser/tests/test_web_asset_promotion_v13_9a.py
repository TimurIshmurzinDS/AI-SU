from pathlib import Path
import json

from src.web_assets.promotion import (
    WebAssetPromotionService,
)


def test_plan_is_read_only_and_idempotent(tmp_path):
    bronze = tmp_path / "bronze"
    sha = "a" * 64
    asset_dir = bronze / sha[:2] / sha
    asset_dir.mkdir(parents=True)
    local = asset_dir / "report.pdf"
    local.write_bytes(b"%PDF-test")

    state = {
        "assets": {
            "webasset_1": {
                "asset_id": "webasset_1",
                "source_name": "kegoc",
                "url": "https://example.org/report.pdf",
                "sha256": sha,
                "status": "PARSED",
            }
        }
    }

    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps(state),
        encoding="utf-8",
    )

    promotion_state = tmp_path / "downstream.json"

    service = WebAssetPromotionService(
        state_path=state_path,
        promotion_state_path=promotion_state,
        bronze_root=bronze,
    )

    result = service.promote(apply=False)

    assert result["mode"] == "DRY_RUN"
    assert result["ready"] == 1
    assert result["promoted"] == 0
    assert result["dwh_written"] is False
    assert result["graphdb_written"] is False
    assert not promotion_state.exists()


def test_plan_skips_already_promoted_snapshot(tmp_path):
    bronze = tmp_path / "bronze"
    sha = "b" * 64
    asset_dir = bronze / sha[:2] / sha
    asset_dir.mkdir(parents=True)
    (asset_dir / "report.pdf").write_bytes(
        b"%PDF-test"
    )

    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps({
            "assets": {
                "webasset_2": {
                    "asset_id": "webasset_2",
                    "source_name": "kegoc",
                    "url": "https://example.org/report.pdf",
                    "sha256": sha,
                    "status": "PARSED",
                }
            }
        }),
        encoding="utf-8",
    )

    key = f"webasset_2:{sha}"
    downstream = tmp_path / "downstream.json"
    downstream.write_text(
        json.dumps({
            "version": "13.9A",
            "processed": {
                key: {
                    "status": "PROMOTED",
                    "generic_asset_id": "asset_123",
                }
            },
        }),
        encoding="utf-8",
    )

    service = WebAssetPromotionService(
        state_path=state_path,
        promotion_state_path=downstream,
        bronze_root=bronze,
    )

    result = service.promote(apply=False)

    assert result["already_promoted"] == 1
    assert result["ready"] == 0
    assert result["rows"][0]["generic_asset_id"] == "asset_123"
