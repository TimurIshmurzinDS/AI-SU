from __future__ import annotations

from typing import Any


class GraphValidationError(
    ValueError
):
    pass


class GraphValidator:
    def validate_value(
        self,
        value: Any,
    ) -> bool:
        if value is None:
            return False

        if isinstance(
            value,
            str,
        ):
            return bool(
                value.strip()
            )

        return True

    def validate_confidence(
        self,
        confidence: float | None,
    ) -> bool:
        if confidence is None:
            return True

        return (
            0.0
            <= confidence
            <= 1.0
        )

    def validate_uri(
        self,
        uri: str | None,
    ) -> bool:
        if not uri:
            return False

        return (
            uri.startswith(
                "http://"
            )
            or
            uri.startswith(
                "https://"
            )
        )
