from abc import ABC, abstractmethod
from datetime import date

from src.sources.models import DiscoveredResource


class BaseConnector(ABC):
    name: str = "base"

    @abstractmethod
    def discover(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        limit: int | None = None,
    ) -> list[DiscoveredResource]:
        raise NotImplementedError
