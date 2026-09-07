import json
import shutil
from pathlib import Path

from src.core.config import settings
from src.ingestion.models import SourceAsset


class RawStore:
    def __init__(
        self,
        bronze_root: Path | None = None,
    ):
        self.root = (
            bronze_root
            or settings.bronze_dir
        )

        self.objects_dir = (
            self.root / "objects"
        )

        self.manifests_dir = (
            self.root / "manifests"
        )

        self.objects_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.manifests_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    def save(
        self,
        asset: SourceAsset,
    ) -> SourceAsset:
        if not asset.sha256:
            raise ValueError(
                "sha256 must be calculated before raw save"
            )

        if not asset.input_path:
            raise ValueError(
                "input_path is required for local files"
            )

        source_path = Path(
            asset.input_path
        )

        suffix = source_path.suffix.lower()

        object_dir = (
            self.objects_dir
            / asset.sha256[:2]
            / asset.sha256
        )

        object_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        destination = (
            object_dir
            / f"original{suffix}"
        )

        if not destination.exists():
            shutil.copy2(
                source_path,
                destination,
            )

        asset.stored_path = str(
            destination.resolve()
        )

        self.write_manifest(asset)

        return asset

    def write_manifest(
        self,
        asset: SourceAsset,
    ) -> Path:
        retrieved_at = asset.retrieved_at

        manifest_dir = (
            self.manifests_dir
            / f"{retrieved_at.year:04d}"
            / f"{retrieved_at.month:02d}"
            / f"{retrieved_at.day:02d}"
        )

        manifest_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        manifest_path = (
            manifest_dir
            / f"{asset.ingestion_id}.json"
        )

        data = asset.model_dump(
            mode="json"
        )

        manifest_path.write_text(
            json.dumps(
                data,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return manifest_path