from abc import ABC, abstractmethod
from typing import Any
from pydantic import BaseModel, Field
from src.extraction.models import ExtractedDocument
from src.ingestion.models import SourceAsset


class ParserInspection(BaseModel):
    parser_name: str
    supported: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class BaseParser(ABC):
    name = "base"

    @abstractmethod
    def supports(self, asset: SourceAsset) -> bool: ...

    @abstractmethod
    def inspect(self, asset: SourceAsset) -> ParserInspection: ...

    @abstractmethod
    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument: ...
