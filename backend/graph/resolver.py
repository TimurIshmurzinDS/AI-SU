from __future__ import annotations

import re
from dataclasses import dataclass

from .reader import GraphReader


@dataclass
class EntityMatch:
    matched: bool

    mention: str

    uri: str | None = None

    label: str | None = None

    rdf_type: str | None = None

    score: float = 0.0

    method: str | None = None


class GraphEntityResolver:
    def __init__(
        self,
        reader: GraphReader,
    ):
        self.reader = reader

    @staticmethod
    def normalize_label(
        value: str,
    ) -> str:
        value = value.strip().lower()

        value = re.sub(
            r"\s+",
            " ",
            value,
        )

        aliases = {
            "ili river": "ile river",
            "river ili": "ile river",
            "река или": "ile river",
            "или": "ile river",
            "іле": "ile river",

            "алматинская область":
                "almaty region",

            "алматы облысы":
                "almaty region",
        }

        return aliases.get(
            value,
            value,
        )

    @staticmethod
    def normalize_local_name(
        value: str,
    ) -> str:
        value = value.strip()

        value = re.sub(
            r"\s+",
            "",
            value,
        )

        value = re.sub(
            r"[^a-zA-Z0-9_-]",
            "",
            value,
        )

        return value

    def resolve(
        self,
        mention: str,
    ) -> EntityMatch:

        # ====================================================
        # 1. URI local-name match
        # ====================================================

        local_name = (
            self.normalize_local_name(
                mention
            )
        )

        if local_name:
            local_matches = (
                self.reader
                .find_by_local_name(
                    local_name
                )
            )

            if len(local_matches) == 1:
                item = local_matches[0]

                return EntityMatch(
                    matched=True,
                    mention=mention,
                    uri=item["uri"],
                    label=item["label"],
                    rdf_type=item["type"],
                    score=1.0,
                    method="uri_local_name",
                )

        # ====================================================
        # 2. Exact label
        # ====================================================

        normalized = (
            self.normalize_label(
                mention
            )
        )

        exact = (
            self.reader
            .find_by_exact_label(
                normalized
            )
        )

        if exact:
            item = exact[0]

            return EntityMatch(
                matched=True,
                mention=mention,
                uri=item["uri"],
                label=item["label"],
                rdf_type=item["type"],
                score=1.0,
                method="exact_label",
            )

        # ====================================================
        # 3. Contains label
        # ====================================================

        contains = (
            self.reader
            .find_by_label_contains(
                normalized
            )
        )

        if len(contains) == 1:
            item = contains[0]

            return EntityMatch(
                matched=True,
                mention=mention,
                uri=item["uri"],
                label=item["label"],
                rdf_type=item["type"],
                score=0.85,
                method="contains_label",
            )

        return EntityMatch(
            matched=False,
            mention=mention,
            score=0.0,
            method="none",
        )
