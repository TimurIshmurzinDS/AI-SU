from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseIngestionSource(ABC):

    @abstractmethod
    def collect(
        self,
    ) -> list[Any]:
        raise NotImplementedError
