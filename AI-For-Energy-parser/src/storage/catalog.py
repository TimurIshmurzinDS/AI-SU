import json
from pathlib import Path

from src.core.config import settings
from src.ingestion.models import SourceAsset


class AssetCatalog:
    """
    Lightweight manifest catalog for the current file-based MVP.

    Later this can be replaced by a metadata DB without changing the
    higher-level extraction logic.
    """

    def __init__(
        self,
        manifests_root: Path | None = None,
    ):
        self.root = (
            manifests_root
            or settings.bronze_dir
            / "manifests"
        )

    def iter_assets(self):
        if not self.root.exists():
            return

        # Multiple manifests can exist for the same ingestion_id because
        # status gets updated during the pipeline. File path stays the same,
        # therefore the latest content is already represented once.
        for path in sorted(
            self.root.rglob("*.json")
        ):
            try:
                data = json.loads(
                    path.read_text(
                        encoding="utf-8"
                    )
                )

                yield (
                    SourceAsset
                    .model_validate(data)
                )

            except Exception:
                continue

    def find_asset(
        self,
        asset_id: str,
    ) -> SourceAsset:
        for asset in self.iter_assets():
            if asset.asset_id == asset_id:
                return asset

        raise KeyError(
            f"Asset not found in manifests: "
            f"{asset_id}"
        )

    def find_by_source(
        self,
        source_name: str,
    ) -> list[SourceAsset]:
        wanted = (
            source_name
            .casefold()
            .strip()
        )

        return [
            asset
            for asset
            in self.iter_assets()
            if (
                asset.source_name
                and asset.source_name
                .casefold()
                .strip()
                == wanted
            )
        ]
