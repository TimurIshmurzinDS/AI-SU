from typing import Any
import pandas as pd

from src.processing.models import FilterRule


def _is_null(value: Any) -> bool:
    try:
        return pd.isna(value)
    except Exception:
        return value is None


def _string(value: Any) -> str:
    if _is_null(value):
        return ""
    return str(value)


class FilterEngine:
    def apply(self, df: pd.DataFrame, rules: list[FilterRule]) -> pd.DataFrame:
        result = df

        for rule in rules:
            if rule.column not in result.columns:
                raise KeyError(
                    f"Filter column '{rule.column}' not found. "
                    f"Available columns: {list(result.columns)}"
                )

            series = result[rule.column]
            op = rule.operator

            if op == "is_null":
                mask = series.isna()

            elif op == "not_null":
                mask = series.notna()

            elif op in {"equals", "not_equals"}:
                if isinstance(rule.value, str) and not rule.case_sensitive:
                    left = series.fillna("").astype(str).str.casefold().str.strip()
                    right = str(rule.value).casefold().strip()
                    mask = left.eq(right)
                else:
                    mask = series.eq(rule.value)

                if op == "not_equals":
                    mask = ~mask

            elif op in {"contains", "not_contains"}:
                needle = "" if rule.value is None else str(rule.value)
                mask = (
                    series.fillna("")
                    .astype(str)
                    .str.contains(
                        needle,
                        case=rule.case_sensitive,
                        regex=False,
                        na=False,
                    )
                )
                if op == "not_contains":
                    mask = ~mask

            elif op in {"in", "not_in"}:
                values = rule.value
                if not isinstance(values, (list, tuple, set)):
                    values = [values]

                if not rule.case_sensitive and all(isinstance(v, str) for v in values):
                    normalized = {str(v).casefold().strip() for v in values}
                    mask = (
                        series.fillna("")
                        .astype(str)
                        .str.casefold()
                        .str.strip()
                        .isin(normalized)
                    )
                else:
                    mask = series.isin(values)

                if op == "not_in":
                    mask = ~mask

            elif op in {"gt", "gte", "lt", "lte"}:
                numeric = pd.to_numeric(series, errors="coerce")
                target = float(rule.value)

                if op == "gt":
                    mask = numeric > target
                elif op == "gte":
                    mask = numeric >= target
                elif op == "lt":
                    mask = numeric < target
                else:
                    mask = numeric <= target

            else:
                raise ValueError(f"Unsupported filter operator: {op}")

            result = result.loc[mask].copy()

        return result
