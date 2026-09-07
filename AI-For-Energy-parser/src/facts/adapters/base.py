from __future__ import annotations

from abc import ABC, abstractmethod

from src.extraction.evidence_models import EvidenceUnit
from src.facts.models import CandidateFact
from src.ingestion.models import SourceAsset


class SourceFactAdapter(ABC):
    name: str = "base"
    priority: int = 0

    @abstractmethod
    def supports(
        self,
        asset: SourceAsset,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def extract(
        self,
        asset: SourceAsset,
        evidence: list[EvidenceUnit],
    ) -> list[CandidateFact]:
        raise NotImplementedError
