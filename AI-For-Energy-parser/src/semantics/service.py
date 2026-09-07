from __future__ import annotations

from src.semantics.builder import (
    SemanticBuilder,
)


class SemanticService:
    def __init__(self):
        self.builder = (
            SemanticBuilder()
        )

    def build_source(
        self,
        source_name: str,
    ):
        return (
            self.builder
            .build_source(
                source_name
            )
        )
