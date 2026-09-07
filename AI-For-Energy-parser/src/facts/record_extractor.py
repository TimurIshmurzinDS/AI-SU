from __future__ import annotations

import json
from typing import Any

from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)


SCALAR_TYPES = (
    str,
    int,
    float,
    bool,
)


def _flatten(
    value: Any,
    prefix: str = "",
):
    if isinstance(
        value,
        dict,
    ):
        for key, child in value.items():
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

    if isinstance(
        value,
        list,
    ):
        for index, child in enumerate(
            value
        ):
            path = (
                f"{prefix}[{index}]"
            )

            yield from _flatten(
                child,
                path,
            )

        return

    yield (
        prefix
        or "value",
        value,
    )


class RecordFactExtractor:
    """
    Generic JSON/XML record extraction.

    Field names are preserved as candidate parameters. Semantic remapping to a
    domain schema happens later; the values are not discarded meanwhile.
    """

    def extract(
        self,
        unit: EvidenceUnit,
        *,
        observation_date=None,
        region=None,
    ) -> list[
        CandidateFact
    ]:
        if unit.kind != "record":
            return []

        content = (
            unit.content
            if isinstance(
                unit.content,
                dict,
            )
            else {}
        )

        record = (
            content.get(
                "record"
            )
            or {}
        )

        facts = []

        for path, value in _flatten(
            record
        ):
            if value is None:
                continue

            if not isinstance(
                value,
                SCALAR_TYPES,
            ):
                value = json.dumps(
                    value,
                    ensure_ascii=False,
                    default=str,
                )

            facts.append(
                CandidateFact(
                    asset_id=(
                        unit.asset_id
                    ),
                    domain="generic_record",
                    parameter=(
                        str(path)
                    ),
                    value=value,
                    value_text=str(
                        value
                    ),
                    observation_date=(
                        observation_date
                    ),
                    region=region,
                    confidence=0.82,
                    extraction_method=(
                        "record_field"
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
                    metadata={
                        "group_id":
                        content.get(
                            "group_id"
                        ),

                        "group_name":
                        content.get(
                            "group_name"
                        ),
                    },
                )
            )

        return facts
