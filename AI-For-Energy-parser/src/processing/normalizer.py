import re
from typing import Any

import pandas as pd


WHITESPACE_RE = re.compile(r"\s+")


def _normalize_string(value: Any) -> Any:
    if not isinstance(value, str):
        return value

    value = value.replace("\u00a0", " ")
    value = WHITESPACE_RE.sub(" ", value).strip()

    return value or None


def _maybe_number(value: Any) -> Any:
    if not isinstance(value, str):
        return value

    text = value.strip()
    if not text:
        return None

    candidate = text.replace("\u00a0", "").replace(" ", "")

    if candidate.count(",") == 1 and "." not in candidate:
        candidate = candidate.replace(",", ".")

    try:
        if re.fullmatch(r"[+-]?\d+", candidate):
            return int(candidate)

        if re.fullmatch(r"[+-]?(?:\d+\.\d+|\.\d+)", candidate):
            return float(candidate)

    except Exception:
        pass

    return value


class DataFrameNormalizer:
    def normalize(
        self,
        df: pd.DataFrame,
        *,
        strings: bool = True,
        numbers: bool = True,
        dates: bool = False,
    ) -> pd.DataFrame:
        result = df.copy()

        for column in result.columns:
            series = result[column]

            if strings and (
                pd.api.types.is_object_dtype(series)
                or pd.api.types.is_string_dtype(series)
            ):
                result[column] = series.map(_normalize_string)

            if numbers and (
                pd.api.types.is_object_dtype(result[column])
                or pd.api.types.is_string_dtype(result[column])
            ):
                converted = result[column].map(_maybe_number)

                original_non_null = result[column].notna().sum()
                numeric_non_null = pd.to_numeric(converted, errors="coerce").notna().sum()

                # Convert the whole column only when most non-empty values are numeric.
                if original_non_null and numeric_non_null / original_non_null >= 0.90:
                    result[column] = pd.to_numeric(converted, errors="coerce")

            if dates and (
                pd.api.types.is_object_dtype(result[column])
                or pd.api.types.is_string_dtype(result[column])
            ):
                parsed = pd.to_datetime(result[column], errors="coerce", dayfirst=True)
                non_null = result[column].notna().sum()
                parsed_non_null = parsed.notna().sum()

                if non_null and parsed_non_null / non_null >= 0.90:
                    result[column] = parsed

        return result
