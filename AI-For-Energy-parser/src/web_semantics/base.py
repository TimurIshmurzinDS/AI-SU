from __future__ import annotations

from abc import ABC, abstractmethod

from src.web_semantics.models import WebSemanticPreview


class BaseWebSemanticAdapter(ABC):
    name = "base"
    priority = 0

    @abstractmethod
    def supports(
        self,
        *,
        source_name: str,
        url: str,
    ) -> bool:
        raise NotImplementedError

    @abstractmethod
    def extract(
        self,
        *,
        source_name: str,
        url: str,
        title: str | None,
        text: str,
    ) -> WebSemanticPreview:
        raise NotImplementedError
