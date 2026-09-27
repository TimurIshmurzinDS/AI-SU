from __future__ import annotations

from src.facts.adapters.base import (
    SourceFactAdapter,
)
from src.facts.adapters.kazhydromet import (
    KazhydrometFactAdapter,
)
from src.facts.adapters.kazhydromet_water_quality import (
    KazhydrometWaterQualityFactAdapter,
)
from src.ingestion.models import SourceAsset


class SourceFactAdapterRegistry:
    def __init__(
        self,
        adapters: list[
            SourceFactAdapter
        ] | None = None,
    ):
        self.adapters = sorted(
            adapters
            or [
                KazhydrometWaterQualityFactAdapter(),
                KazhydrometFactAdapter(),
            ],
            key=lambda item: (
                item.priority
            ),
            reverse=True,
        )

    def register(
        self,
        adapter: SourceFactAdapter,
    ):
        self.adapters.append(
            adapter
        )

        self.adapters.sort(
            key=lambda item: (
                item.priority
            ),
            reverse=True,
        )

    def match(
        self,
        asset: SourceAsset,
    ) -> SourceFactAdapter | None:
        for adapter in self.adapters:
            if adapter.supports(
                asset
            ):
                return adapter

        return None

    def describe(self) -> list[dict]:
        return [
            {
                "name":
                adapter.name,

                "priority":
                adapter.priority,
            }
            for adapter
            in self.adapters
        ]
