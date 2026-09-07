from __future__ import annotations

from abc import ABC, abstractmethod

from src.semantics.models import SemanticDecomposition


class SemanticAdapter(ABC):
    source_name: str = ""
    priority: int = 0

    @abstractmethod
    def decompose_entity(
        self,
        *,
        canonical_name: str,
        entity_type: str,
        region: str | None,
    ) -> SemanticDecomposition:
        raise NotImplementedError
