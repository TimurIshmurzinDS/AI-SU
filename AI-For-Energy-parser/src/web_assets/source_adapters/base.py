from __future__ import annotations
from abc import ABC, abstractmethod

class SourceSpecificDiscoveryAdapter(ABC):
    name = "base"

    @abstractmethod
    def supports(self, source_name: str) -> bool:
        ...

    @abstractmethod
    def discover(self, *, policy, generic_discovery):
        ...
