from __future__ import annotations

import json
from typing import Any


def split_value(
    value: Any,
) -> tuple[
    float | None,
    str | None,
    str | None,
]:
    """
    Store values without losing type information.

    numeric  -> value_numeric
    str      -> value_text
    object   -> value_json (serialized JSON)
    """
    if isinstance(
        value,
        bool,
    ):
        return (
            None,
            None,
            json.dumps(
                value,
                ensure_ascii=False,
            ),
        )

    if isinstance(
        value,
        (
            int,
            float,
        ),
    ):
        return (
            float(value),
            None,
            None,
        )

    if isinstance(
        value,
        str,
    ):
        return (
            None,
            value,
            None,
        )

    if value is None:
        return (
            None,
            None,
            None,
        )

    return (
        None,
        None,
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ),
    )
