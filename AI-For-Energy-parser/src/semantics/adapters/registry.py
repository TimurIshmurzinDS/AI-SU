from __future__ import annotations

from src.semantics.adapters.base import SemanticAdapter
from src.semantics.adapters.kazhydromet import (
    KazhydrometSemanticAdapter,
)


class SemanticAdapterRegistry:
    def __init__(self):
        self.adapters: list[
            SemanticAdapter
        ] = [
            KazhydrometSemanticAdapter(),
        ]

        self.adapters.sort(
            key=lambda adapter: (
                adapter.priority
            ),
            reverse=True,
        )

    def for_source(
        self,
        source_name: str | None,
    ) -> SemanticAdapter | None:
        source_key = (
            str(
                source_name
                or ""
            )
            .strip()
            .casefold()
        )

        for adapter in (
            self.adapters
        ):
            if (
                adapter.source_name
                .strip()
                .casefold()
                == source_key
            ):
                return adapter

        return None

    def describe(
        self,
    ) -> list[dict]:
        return [
            {
                "source":
                adapter.source_name,

                "adapter":
                adapter.__class__.__name__,

                "priority":
                adapter.priority,
            }
            for adapter
            in self.adapters
        ]
