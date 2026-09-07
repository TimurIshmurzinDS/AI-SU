from __future__ import annotations

from typing import Any

from .base import (
    BaseIngestionSource,
)


class DatabaseSource(
    BaseIngestionSource
):
    """
    Placeholder for automatic ingestion from
    relational databases or external systems.

    Future implementation:
    - cursor / last processed ID;
    - updated_at polling;
    - batch size;
    - source credentials;
    """

    def collect(
        self,
    ) -> list[
        dict[str, Any]
    ]:
        return []
