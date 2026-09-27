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

                asset = SourceAsset.model_validate(data)
                self._relocate_stored_path(asset)
                yield asset

            except Exception:
                continue

    def _relocate_stored_path(self, asset: SourceAsset) -> None:
        """Resolve content-addressed objects after a workspace relocation.

        Historic manifests intentionally retain their original absolute paths,
        but parsing must not depend on the checkout living at that location.
        The SHA-addressed object under the active Bronze root is authoritative.
        """
        if asset.stored_path and Path(asset.stored_path).is_file():
            return
        if not asset.sha256:
            return

        object_dir = self.root.parent / "objects" / asset.sha256[:2] / asset.sha256
        if not object_dir.is_dir():
            return

        suffixes = []
        for value in (asset.stored_path, asset.original_filename):
            suffix = Path(value or "").suffix.casefold()
            if suffix and suffix not in suffixes:
                suffixes.append(suffix)
        candidates = [object_dir / f"original{suffix}" for suffix in suffixes]
        candidates.extend(sorted(object_dir.glob("original.*")))
        relocated = next((path for path in candidates if path.is_file()), None)
        if relocated is not None:
            asset.stored_path = str(relocated.resolve())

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
