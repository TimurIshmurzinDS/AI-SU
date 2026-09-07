from __future__ import annotations

import json

from src.extraction.evidence_models import (
    EvidenceUnit,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)


class SpatialFactExtractor:
    def extract(
        self,
        unit: EvidenceUnit,
        *,
        observation_date=None,
        region=None,
    ):
        if (
            unit.kind
            != "spatial_feature"
        ):
            return []

        content = (
            unit.content
            if isinstance(
                unit.content,
                dict,
            )
            else {}
        )

        geometry = (
            content.get(
                "geometry"
            )
        )

        properties = (
            content.get(
                "properties"
            )
            or {}
        )

        evidence = [
            FactEvidenceRef(
                evidence_id=(
                    unit.evidence_id
                ),
                kind=unit.kind,
                locator=unit.locator,
            )
        ]

        facts = []

        if geometry is not None:
            facts.append(
                CandidateFact(
                    asset_id=(
                        unit.asset_id
                    ),
                    domain="spatial",
                    parameter="geometry",
                    value=json.dumps(
                        geometry,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    value_text=json.dumps(
                        geometry,
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    observation_date=(
                        observation_date
                    ),
                    region=region,
                    confidence=0.95,
                    extraction_method=(
                        "spatial_geometry"
                    ),
                    evidence=evidence,
                    metadata={
                        "original_crs":
                        content.get(
                            "original_crs"
                        )
                    },
                )
            )

        for key, value in (
            properties.items()
        ):
            if value is None:
                continue

            if not isinstance(
                value,
                (
                    str,
                    int,
                    float,
                    bool,
                ),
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
                    domain=(
                        "spatial_property"
                    ),
                    parameter=str(
                        key
                    ),
                    value=value,
                    value_text=str(
                        value
                    ),
                    observation_date=(
                        observation_date
                    ),
                    region=region,
                    confidence=0.90,
                    extraction_method=(
                        "spatial_property"
                    ),
                    evidence=evidence,
                )
            )

        return facts
