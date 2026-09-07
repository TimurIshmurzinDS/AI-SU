from __future__ import annotations

from abc import ABC, abstractmethod

from src.extraction.evidence_models import EvidenceUnit
from src.facts.models import CandidateFact
from src.ingestion.models import SourceAsset


class EntityRepairAdapter(ABC):
    name: str = "base"
    priority: int = 0

    @abstractmethod
    def supports(
        self,
        asset: SourceAsset,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def repair(
        self,
        asset: SourceAsset,
        evidence: list[EvidenceUnit],
        facts: list[CandidateFact],
    ) -> tuple[
        list[CandidateFact],
        dict,
    ]:
        raise NotImplementedError
