from src.core.exceptions import UnsupportedFormatError
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser


class ParserRegistry:
    def __init__(self):
        self._parsers: list[BaseParser] = []

    def register(self, parser: BaseParser) -> None:
        self._parsers.append(parser)

    def resolve(self, asset: SourceAsset) -> BaseParser:
        for parser in self._parsers:
            if parser.supports(asset):
                return parser
        raise UnsupportedFormatError(
            f"No parser registered for format={asset.detected_format.value}"
        )

    @property
    def parsers(self) -> list[BaseParser]:
        return list(self._parsers)
