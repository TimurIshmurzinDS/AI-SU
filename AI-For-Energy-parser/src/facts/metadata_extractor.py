from __future__ import annotations

from typing import Any

from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)


IMPORTANT_KEYS = {
    "publication_date",
    "region_hint",
    "source_name",
    "source_url",
    "original_filename",
    "detected_format",
    "detected_mime",
}


def _flatten(
    value: Any,
    prefix: str = "",
):
    if isinstance(
        value,
        dict,
    ):
        for key, child in (
            value.items()
        ):
            path = (
                f"{prefix}.{key}"
                if prefix
                else str(key)
            )

            yield from _flatten(
                child,
                path,
            )

        return

    yield (
        prefix,
        value,
    )


class MetadataFactExtractor:
    """
    Metadata is already preserved in Evidence. This extractor emits only useful
    source/document context candidates instead of exploding every internal
    technical field into DWH-like facts.
    """

    def extract(
        self,
        unit: EvidenceUnit,
    ) -> list[CandidateFact]:
        if unit.kind != "metadata":
            return []

        content = (
            unit.content
            if isinstance(
                unit.content,
                dict,
            )
            else {}
        )

        facts = []

        for path, value in _flatten(
            content
        ):
            leaf = (
                path.split(".")[-1]
                if path
                else ""
            )

            if leaf not in (
                IMPORTANT_KEYS
            ):
                continue

            if value in (
                None,
                "",
            ):
                continue

            facts.append(
                CandidateFact(
                    asset_id=(
                        unit.asset_id
                    ),
                    domain=(
                        "source_metadata"
                    ),
                    parameter=path,
                    value=(
                        str(value)
                        if not isinstance(
                            value,
                            (
                                str,
                                int,
                                float,
                                bool,
                            ),
                        )
                        else value
                    ),
                    value_text=str(
                        value
                    ),
                    confidence=0.98,
                    extraction_method=(
                        "metadata_field"
                    ),
                    evidence=[
                        FactEvidenceRef(
                            evidence_id=(
                                unit
                                .evidence_id
                            ),
                            kind=unit.kind,
                            locator=(
                                unit.locator
                            ),
                        )
                    ],
                )
            )

        return facts
