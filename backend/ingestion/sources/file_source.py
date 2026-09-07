from __future__ import annotations

from pathlib import Path

from .base import (
    BaseIngestionSource,
)


class FileSource(
    BaseIngestionSource
):

    SUPPORTED = {
        ".pdf",
        ".csv",
        ".xlsx",
        ".xls",
        ".json",
    }

    def __init__(
        self,
        directory: str | Path,
    ):
        self.directory = Path(
            directory
        )

    def collect(
        self,
    ) -> list[Path]:

        if not self.directory.exists():
            return []

        result = []

        for path in (
            self.directory.iterdir()
        ):
            if not path.is_file():
                continue

            if (
                path.suffix.lower()
                not in self.SUPPORTED
            ):
                continue

            result.append(path)

        return sorted(
            result,
            key=lambda item:
                item.name.lower(),
        )
