from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

TRAILING_STARS = re.compile(r"\s*(?P<marker>\*{1,5})\s*$")


@dataclass(frozen=True)
class CleanedEntityName:
    source_name: str | None
    raw_name: str
    canonical_name: str
    annotations: dict[str, Any] = field(default_factory=dict)


class EntityNameCleaner:
    def clean(
        self,
        *,
        source_name: str | None,
        raw_name: str,
    ) -> CleanedEntityName:
        source_key = str(source_name or "").strip().casefold()

        if source_key == "kazhydromet":
            return self._kazhydromet(
                source_name=source_name,
                raw_name=raw_name,
            )

        return CleanedEntityName(
            source_name=source_name,
            raw_name=raw_name,
            canonical_name=" ".join(str(raw_name).strip().split()),
        )

    def _kazhydromet(
        self,
        *,
        source_name: str | None,
        raw_name: str,
    ) -> CleanedEntityName:
        text = " ".join(str(raw_name).strip().split())
        match = TRAILING_STARS.search(text)
        annotations = {}

        if match:
            marker = match.group("marker")
            text = text[:match.start()].rstrip()
            annotations["source_footnote_marker"] = marker
            annotations["source_footnote_count"] = len(marker)

        return CleanedEntityName(
            source_name=source_name,
            raw_name=raw_name,
            canonical_name=text,
            annotations=annotations,
        )
