from datetime import date, datetime
from typing import Any
import re


INT_RE = re.compile(r"^[+-]?\d+$")
FLOAT_RE = re.compile(r"^[+-]?(?:\d+(?:[.,]\d+)?|\.\d+)$")


def infer_scalar_type(value: Any) -> tuple[str, float]:
    if value is None:
        return "null", 1.0
    if isinstance(value, bool):
        return "boolean", 1.0
    if isinstance(value, int) and not isinstance(value, bool):
        return "integer", 1.0
    if isinstance(value, float):
        return "float", 1.0
    if isinstance(value, (date, datetime)):
        return "datetime", 1.0

    text = str(value).strip()
    if not text:
        return "empty", 1.0
    if INT_RE.match(text):
        return "integer", 0.95
    if FLOAT_RE.match(text):
        return "float", 0.90
    return "string", 0.95


def infer_column_type(values: list[Any]) -> tuple[str, float]:
    values = [v for v in values if v not in (None, "")]
    if not values:
        return "null", 1.0

    counts: dict[str, int] = {}
    for value in values:
        kind, _ = infer_scalar_type(value)
        counts[kind] = counts.get(kind, 0) + 1

    best = max(counts, key=counts.get)
    return best, counts[best] / len(values)
