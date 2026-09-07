from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from ..schemas import ParsedPayload


class BaseParser(ABC):

    @abstractmethod
    def parse_file(
        self,
        path: str | Path,
    ) -> ParsedPayload:
        raise NotImplementedError


    def parse_payload(
        self,
        payload: Any,
    ) -> ParsedPayload:
        raise NotImplementedError
