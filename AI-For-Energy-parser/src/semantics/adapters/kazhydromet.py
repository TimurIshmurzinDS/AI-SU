from __future__ import annotations

import re

from src.semantics.adapters.base import SemanticAdapter
from src.semantics.models import (
    SemanticComponent,
    SemanticDecomposition,
)


SPACE_RE = re.compile(r"\s+")

# Source notation currently observed in Kazhydromet hydrology bulletins:
#
#   Аса өз.-Кұмсуат а.
#   Токташ өз.-Жауғаш-Батыр а.
#   Балкаш к.-Мынарал a.
#   Билікөл к.-демалыс орны
#
# We only decompose syntax that is explicit. Unknown structures are skipped
# rather than guessed.

WATER_BODY_PATTERNS = (
    (
        re.compile(
            r"^(?P<name>.+?)\s+өз\.\s*$",
            re.IGNORECASE,
        ),
        "river",
        "өз.",
    ),
    (
        re.compile(
            r"^(?P<name>.+?)\s+к\.\s*$",
            re.IGNORECASE,
        ),
        "lake",
        "к.",
    ),
)

PLACE_PATTERNS = (
    (
        re.compile(
            r"^(?P<name>.+?)\s+[аa]\.\s*$",
            re.IGNORECASE,
        ),
        "settlement",
        "village_abbreviation",
    ),
    (
        re.compile(
            r"^(?P<name>.+?)\s+қ\.\s*$",
            re.IGNORECASE,
        ),
        "settlement",
        "city_abbreviation",
    ),
)


def _clean(
    value: str,
) -> str:
    return SPACE_RE.sub(
        " ",
        str(value).strip(),
    )


class KazhydrometSemanticAdapter(
    SemanticAdapter
):
    source_name = "kazhydromet"
    priority = 100

    def decompose_entity(
        self,
        *,
        canonical_name: str,
        entity_type: str,
        region: str | None,
    ) -> SemanticDecomposition:
        if entity_type != "hydrological_station":
            return SemanticDecomposition(
                matched=False,
                source_text=canonical_name,
            )

        text = _clean(
            canonical_name
        )

        if "-" not in text:
            return SemanticDecomposition(
                matched=False,
                source_text=text,
                warnings=(
                    "NO_EXPLICIT_STATION_SEPARATOR",
                ),
            )

        left, right = text.split(
            "-",
            1,
        )

        left = _clean(
            left
        )

        right = _clean(
            right
        )

        water_body = (
            self._parse_water_body(
                left
            )
        )

        if water_body is None:
            return SemanticDecomposition(
                matched=False,
                source_text=text,
                warnings=(
                    "WATER_BODY_NOT_EXPLICIT",
                ),
            )

        place = self._parse_place(
            right
        )

        unresolved = None

        if place is None and right:
            # Keep the descriptor as evidence metadata; do not create a vague
            # global entity such as simply "демалыс орны".
            unresolved = right

        return SemanticDecomposition(
            matched=True,
            source_text=text,
            water_body=water_body,
            place=place,
            unresolved_location_descriptor=(
                unresolved
            ),
            extraction_method=(
                "kazhydromet_explicit_station_name_structure"
            ),
        )

    def _parse_water_body(
        self,
        value: str,
    ) -> SemanticComponent | None:
        for (
            pattern,
            entity_type,
            marker,
        ) in WATER_BODY_PATTERNS:
            match = pattern.match(
                value
            )

            if not match:
                continue

            name = _clean(
                match.group(
                    "name"
                )
            )

            if not name:
                return None

            return SemanticComponent(
                raw_text=value,
                canonical_name=name,
                entity_type=entity_type,
                confidence=0.99,
                role="observed_water_body",
                metadata={
                    "source_type_marker":
                    marker,
                },
            )

        return None

    def _parse_place(
        self,
        value: str,
    ) -> SemanticComponent | None:
        for (
            pattern,
            entity_type,
            marker_type,
        ) in PLACE_PATTERNS:
            match = pattern.match(
                value
            )

            if not match:
                continue

            name = _clean(
                match.group(
                    "name"
                )
            )

            if not name:
                return None

            return SemanticComponent(
                raw_text=value,
                canonical_name=name,
                entity_type=entity_type,
                confidence=0.98,
                role="station_location",
                metadata={
                    "source_place_marker":
                    marker_type,
                },
            )

        return None
