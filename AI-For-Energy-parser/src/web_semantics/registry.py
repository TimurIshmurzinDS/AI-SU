from __future__ import annotations

from src.web_semantics.adapters import (
    GEMHydropowerSemanticAdapter,
    IHAOutlook2025SemanticAdapter,
    KEGOCSemanticAdapter,
)
from src.web_semantics.base import BaseWebSemanticAdapter


class WebSemanticAdapterRegistry:
    def __init__(
        self,
    ):
        self._adapters: list[
            BaseWebSemanticAdapter
        ] = [
            KEGOCSemanticAdapter(),
            GEMHydropowerSemanticAdapter(),
            IHAOutlook2025SemanticAdapter(),
        ]

        self._adapters.sort(
            key=lambda adapter: (
                adapter.priority
            ),
            reverse=True,
        )

    def all(
        self,
    ) -> list[
        BaseWebSemanticAdapter
    ]:
        return list(
            self._adapters
        )

    def find(
        self,
        *,
        source_name: str,
        url: str,
    ) -> BaseWebSemanticAdapter:
        for adapter in (
            self._adapters
        ):
            if adapter.supports(
                source_name=source_name,
                url=url,
            ):
                return adapter

        raise KeyError(
            (
                "No web semantic adapter for "
                f"source={source_name!r}, "
                f"url={url!r}"
            )
        )
