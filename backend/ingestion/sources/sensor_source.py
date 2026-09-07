from __future__ import annotations

from typing import Any

from .base import (
    BaseIngestionSource,
)


class SensorSource(
    BaseIngestionSource
):

    def __init__(self):
        self.buffer: list[
            dict[str, Any]
        ] = []

    def push(
        self,
        payload: dict[
            str,
            Any,
        ],
    ):
        self.buffer.append(
            payload
        )

    def collect(
        self,
    ) -> list[
        dict[str, Any]
    ]:

        items = list(
            self.buffer
        )

        self.buffer.clear()

        return items
