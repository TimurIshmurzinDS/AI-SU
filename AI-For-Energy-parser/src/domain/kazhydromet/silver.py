import json
from pathlib import Path

import pandas as pd

from src.core.config import settings
from src.core.models import utc_now
from src.domain.kazhydromet.models import (
    KazhydrometExtractionResult,
)


class KazhydrometSilverStore:
    def __init__(
        self,
        root: Path | None = None,
    ):
        self.root = (
            root
            or settings.silver_dir
            / "kazhydromet"
        )

        self.root.mkdir(
            parents=True,
            exist_ok=True,
        )

    def save(
        self,
        result: KazhydrometExtractionResult,
    ) -> dict[str, Path | None]:
        target = (
            self.root
            / result.region.casefold()
            / result.publication_date.isoformat()
            / result.asset_id
        )

        target.mkdir(
            parents=True,
            exist_ok=True,
        )

        hydrology_df = pd.DataFrame(
            [
                item.model_dump(
                    mode="json"
                )
                for item
                in result.hydrology
            ]
        )

        reservoir_df = pd.DataFrame(
            [
                item.model_dump(
                    mode="json"
                )
                for item
                in result.reservoirs
            ]
        )

        outputs: dict[
            str,
            Path | None
        ] = {
            "hydrology_parquet": None,
            "hydrology_csv": None,
            "hydrology_jsonl": None,
            "reservoir_parquet": None,
            "reservoir_csv": None,
            "reservoir_jsonl": None,
            "manifest": None,
        }

        if not hydrology_df.empty:
            hydrology_parquet = (
                target
                / "hydrology.parquet"
            )

            hydrology_csv = (
                target
                / "hydrology.csv"
            )

            hydrology_jsonl = (
                target
                / "hydrology.jsonl"
            )

            hydrology_df.to_parquet(
                hydrology_parquet,
                index=False,
            )

            hydrology_df.to_csv(
                hydrology_csv,
                index=False,
                encoding="utf-8-sig",
            )

            hydrology_df.to_json(
                hydrology_jsonl,
                orient="records",
                lines=True,
                force_ascii=False,
            )

            outputs.update(
                {
                    "hydrology_parquet":
                    hydrology_parquet,

                    "hydrology_csv":
                    hydrology_csv,

                    "hydrology_jsonl":
                    hydrology_jsonl,
                }
            )

        if not reservoir_df.empty:
            reservoir_parquet = (
                target
                / "reservoirs.parquet"
            )

            reservoir_csv = (
                target
                / "reservoirs.csv"
            )

            reservoir_jsonl = (
                target
                / "reservoirs.jsonl"
            )

            reservoir_df.to_parquet(
                reservoir_parquet,
                index=False,
            )

            reservoir_df.to_csv(
                reservoir_csv,
                index=False,
                encoding="utf-8-sig",
            )

            reservoir_df.to_json(
                reservoir_jsonl,
                orient="records",
                lines=True,
                force_ascii=False,
            )

            outputs.update(
                {
                    "reservoir_parquet":
                    reservoir_parquet,

                    "reservoir_csv":
                    reservoir_csv,

                    "reservoir_jsonl":
                    reservoir_jsonl,
                }
            )

        manifest = {
            "asset_id":
            result.asset_id,

            "publication_date":
            result.publication_date
            .isoformat(),

            "region":
            result.region,

            "created_at":
            utc_now().isoformat(),

            "hydrology_rows":
            len(result.hydrology),

            "reservoir_rows":
            len(result.reservoirs),

            "warnings":
            result.warnings,

            "files": {
                key:
                str(value)
                if value
                else None

                for key, value
                in outputs.items()

                if key != "manifest"
            },
        }

        manifest_path = (
            target
            / "manifest.json"
        )

        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        outputs[
            "manifest"
        ] = manifest_path

        return outputs
