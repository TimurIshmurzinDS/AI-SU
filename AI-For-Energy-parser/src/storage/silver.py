import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.core.config import settings
from src.core.models import utc_now


SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _safe_name(value: str) -> str:
    value = SAFE_RE.sub("_", value.strip())
    return value.strip("_") or "dataset"


def _stringify_value(value: Any) -> Any:
    """
    Convert values that are unsafe/ambiguous for flat Parquet columns
    into stable textual representations.

    None/NaN stay null.
    """
    if value is None:
        return None

    try:
        if pd.isna(value):
            return None
    except Exception:
        pass

    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return value.hex()

    if isinstance(value, (dict, list, tuple, set)):
        try:
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
        except Exception:
            return str(value)

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    return str(value)


def _is_numeric_value(value: Any) -> bool:
    # bool is intentionally excluded from numeric handling.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def make_parquet_safe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Return a copy of the dataframe with stable Arrow-compatible column types.

    Policy:
    - native numeric/date/bool pandas dtypes are preserved;
    - object columns containing only numeric values are converted to numeric;
    - object columns containing only strings stay strings;
    - mixed object columns (e.g. int + str in Turbines) are converted to string;
    - nested values are JSON-stringified.

    The original extracted/processed dataframe is not mutated.
    """
    result = df.copy()
    coercions: dict[str, Any] = {}

    for column in result.columns:
        series = result[column]

        if not pd.api.types.is_object_dtype(series):
            continue

        non_null = []
        for value in series.tolist():
            try:
                if pd.isna(value):
                    continue
            except Exception:
                pass

            if value is not None:
                non_null.append(value)

        if not non_null:
            # Keep all-null object columns as nullable strings.
            result[column] = series.astype("string")
            coercions[str(column)] = {
                "action": "all_null_object_to_string",
                "python_types": [],
            }
            continue

        python_types = sorted({type(value).__name__ for value in non_null})

        if all(_is_numeric_value(value) for value in non_null):
            result[column] = pd.to_numeric(series, errors="coerce")
            coercions[str(column)] = {
                "action": "object_to_numeric",
                "python_types": python_types,
            }
            continue

        if all(isinstance(value, bool) for value in non_null):
            result[column] = series.astype("boolean")
            coercions[str(column)] = {
                "action": "object_to_boolean",
                "python_types": python_types,
            }
            continue

        if all(isinstance(value, str) for value in non_null):
            result[column] = series.astype("string")
            coercions[str(column)] = {
                "action": "object_to_string",
                "python_types": python_types,
            }
            continue

        # Mixed flat types or nested structures:
        # stabilize the entire column as nullable string.
        result[column] = series.map(_stringify_value).astype("string")
        coercions[str(column)] = {
            "action": "mixed_object_to_string",
            "python_types": python_types,
        }

    return result, coercions


class SilverStore:
    def __init__(self, root: Path | None = None):
        self.root = root or settings.silver_dir
        self.root.mkdir(parents=True, exist_ok=True)

    def save(
        self,
        df: pd.DataFrame,
        *,
        asset_id: str,
        source_filename: str,
        config: dict[str, Any],
        stats: dict[str, Any],
        output_name: str | None = None,
    ) -> dict[str, Path]:
        name = _safe_name(output_name or Path(source_filename).stem)
        target_dir = self.root / name / asset_id
        target_dir.mkdir(parents=True, exist_ok=True)

        parquet_path = target_dir / "data.parquet"
        jsonl_path = target_dir / "data.jsonl"
        csv_path = target_dir / "data.csv"
        manifest_path = target_dir / "manifest.json"

        # Important:
        # Silver serialization gets its own safe copy.
        # We do NOT mutate the processed dataframe or raw Extraction IR.
        parquet_df, parquet_coercions = make_parquet_safe(df)

        parquet_df.to_parquet(
            parquet_path,
            index=False,
            engine="pyarrow",
        )

        # Use the same storage-safe representation for all Silver exports.
        # This guarantees CSV/JSONL/Parquet represent the same canonical table.
        parquet_df.to_json(
            jsonl_path,
            orient="records",
            lines=True,
            force_ascii=False,
            date_format="iso",
        )

        parquet_df.to_csv(
            csv_path,
            index=False,
            encoding="utf-8-sig",
        )

        manifest = {
            "asset_id": asset_id,
            "source_filename": source_filename,
            "created_at": utc_now().isoformat(),
            "row_count": len(parquet_df),
            "column_count": len(parquet_df.columns),
            "columns": list(parquet_df.columns),
            "dtypes": {
                str(column): str(dtype)
                for column, dtype in parquet_df.dtypes.items()
            },
            "storage_coercions": parquet_coercions,
            "processing_config": config,
            "processing_stats": stats,
            "files": {
                "parquet": str(parquet_path),
                "jsonl": str(jsonl_path),
                "csv": str(csv_path),
            },
        }

        manifest_path.write_text(
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return {
            "parquet": parquet_path,
            "jsonl": jsonl_path,
            "csv": csv_path,
            "manifest": manifest_path,
        }
