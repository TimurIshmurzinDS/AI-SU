from __future__ import annotations

from src.facts.entity_repair.base import (
    EntityRepairAdapter,
)
from src.facts.entity_repair.kazhydromet import (
    KazhydrometOCREntityRepair,
)
from src.ingestion.models import SourceAsset


class EntityRepairRegistry:
    def __init__(
        self,
        adapters: list[
            EntityRepairAdapter
        ] | None = None,
    ):
        self.adapters = sorted(
            adapters
            or [
                KazhydrometOCREntityRepair(),
            ],
            key=lambda item: (
                item.priority
            ),
            reverse=True,
        )

    def match(
        self,
        asset: SourceAsset,
    ) -> (
        EntityRepairAdapter
        | None
    ):
        for adapter in (
            self.adapters
        ):
            if adapter.supports(
                asset
            ):
                return adapter

        return None

    def describe(self):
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
