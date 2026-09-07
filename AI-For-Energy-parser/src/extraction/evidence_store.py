import json
from collections import Counter
from pathlib import Path

from src.core.config import settings
from src.extraction.evidence_models import (
    EvidenceManifest,
    EvidenceUnit,
)


class EvidenceStore:
    def __init__(
        self,
        root: Path | None = None,
    ):
        self.root = (
            root
            or settings.storage_root
            / "evidence"
        )

        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def save(
        self,
        asset_id: str,
        units: list[EvidenceUnit],
    ) -> tuple[
        Path,
        Path,
        EvidenceManifest,
    ]:
        target_dir = (
            self.root
            / asset_id
        )

        target_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        evidence_path = (
            target_dir
            / "evidence.jsonl"
        )

        manifest_path = (
            target_dir
            / "manifest.json"
        )

        with evidence_path.open(
            "w",
            encoding="utf-8",
        ) as handle:
            for unit in units:
                handle.write(
                    json.dumps(
                        unit.model_dump(
                            mode="json"
                        ),
                        ensure_ascii=False,
                        default=str,
                    )
                    + "\n"
                )

        counts = Counter(
            unit.kind
            for unit
            in units
        )

        manifest = (
            EvidenceManifest(
                asset_id=asset_id,
                total_units=len(units),
                counts=dict(counts),
                evidence_path=str(
                    evidence_path
                    .resolve()
                ),
            )
        )

        manifest_path.write_text(
            json.dumps(
                manifest.model_dump(
                    mode="json"
                ),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return (
            evidence_path,
            manifest_path,
            manifest,
        )

    def load(
        self,
        asset_id: str,
    ) -> list[EvidenceUnit]:
        path = (
            self.root
            / asset_id
            / "evidence.jsonl"
        )

        if not path.exists():
            raise FileNotFoundError(
                f"Evidence not found "
                f"for asset {asset_id}: "
                f"{path}"
            )

        units = []

        with path.open(
            "r",
            encoding="utf-8",
        ) as handle:
            for line in handle:
                if not line.strip():
                    continue

                units.append(
                    EvidenceUnit
                    .model_validate_json(
                        line
                    )
                )

        return units
