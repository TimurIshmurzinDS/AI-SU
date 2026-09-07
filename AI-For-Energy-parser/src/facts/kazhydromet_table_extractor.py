from __future__ import annotations

from collections import defaultdict
from typing import Any

from src.domain.kazhydromet.extractor import (
    KazhydrometHydrologyExtractor,
)
from src.extraction.evidence_models import EvidenceUnit
from src.extraction.models import (
    ExtractedDocument,
    ExtractedTable,
    ExtractedValue,
    SourceLocator,
)
from src.facts.models import (
    CandidateFact,
    FactEvidenceRef,
)
from src.ingestion.models import SourceAsset


def _entity_key(value: str | None) -> str | None:
    if value is None:
        return None

    text = " ".join(
        str(value).casefold().split()
    )

    return text or None


def _row_order(unit: EvidenceUnit) -> tuple[int, int]:
    metadata_index = unit.metadata.get(
        "row_index"
    )

    if isinstance(metadata_index, int):
        primary = metadata_index
    else:
        primary = 10**9

    locator_row = (
        unit.locator.row
        if unit.locator
        and unit.locator.row is not None
        else 10**9
    )

    return (
        primary,
        locator_row,
    )


def _reconstruct_tables(
    units: list[EvidenceUnit],
) -> tuple[
    list[ExtractedTable],
    dict[tuple[str, int | None], EvidenceUnit],
    dict[str, list[EvidenceUnit]],
]:
    groups: dict[
        str,
        list[EvidenceUnit],
    ] = defaultdict(list)

    for unit in units:
        if unit.kind != "table_row":
            continue

        content = (
            unit.content
            if isinstance(
                unit.content,
                dict,
            )
            else {}
        )

        table_id = (
            content.get("table_id")
            or unit.metadata.get(
                "table_id"
            )
        )

        if not table_id:
            continue

        groups[
            str(table_id)
        ].append(unit)

    tables = []
    row_evidence = {}
    table_evidence = {}

    for table_id, rows in groups.items():
        rows = sorted(
            rows,
            key=_row_order,
        )

        first_content = (
            rows[0].content
            if isinstance(
                rows[0].content,
                dict,
            )
            else {}
        )

        columns = list(
            first_content.get(
                "columns"
            )
            or []
        )

        if not columns:
            values = (
                first_content.get(
                    "values"
                )
                or {}
            )

            if isinstance(
                values,
                dict,
            ):
                columns = list(
                    values.keys()
                )

        if not columns:
            continue

        extracted_rows = []

        for unit in rows:
            content = (
                unit.content
                if isinstance(
                    unit.content,
                    dict,
                )
                else {}
            )

            values = (
                content.get("values")
                or {}
            )

            if not isinstance(
                values,
                dict,
            ):
                continue

            row = []

            for column in columns:
                row.append(
                    ExtractedValue(
                        raw_value=(
                            values.get(
                                column
                            )
                        ),
                        locator=(
                            unit.locator
                            or SourceLocator(
                                asset_id=(
                                    unit.asset_id
                                ),
                                table_id=(
                                    table_id
                                ),
                            )
                        ),
                    )
                )

            extracted_rows.append(
                row
            )

            source_row = (
                unit.locator.row
                if unit.locator
                else None
            )

            row_evidence[
                (
                    table_id,
                    source_row,
                )
            ] = unit

        locator = (
            rows[0].locator
            or SourceLocator(
                asset_id=(
                    rows[0].asset_id
                ),
                table_id=table_id,
            )
        )

        table = ExtractedTable(
            table_id=table_id,
            name=(
                first_content.get(
                    "table_name"
                )
                or rows[0]
                .metadata.get(
                    "table_name"
                )
            ),
            columns=columns,
            rows=extracted_rows,
            locator=locator,
            metadata={
                key: value
                for key, value
                in rows[0]
                .metadata.items()
                if key
                not in {
                    "row_index",
                }
            },
        )

        tables.append(
            table
        )

        table_evidence[
            table_id
        ] = rows

    return (
        tables,
        row_evidence,
        table_evidence,
    )


def _evidence_ref(
    *,
    table_id: str | None,
    source_row: int | None,
    row_evidence: dict[
        tuple[str, int | None],
        EvidenceUnit,
    ],
    table_evidence: dict[
        str,
        list[EvidenceUnit],
    ],
) -> list[FactEvidenceRef]:
    unit = None

    if table_id is not None:
        unit = row_evidence.get(
            (
                table_id,
                source_row,
            )
        )

        if (
            unit is None
            and table_id
            in table_evidence
            and table_evidence[
                table_id
            ]
        ):
            unit = (
                table_evidence[
                    table_id
                ][0]
            )

    if unit is None:
        return []

    return [
        FactEvidenceRef(
            evidence_id=(
                unit.evidence_id
            ),
            kind=unit.kind,
            locator=unit.locator,
        )
    ]


def _confidence(
    quality_flags: list[str],
) -> float:
    if (
        "CORRUPT_NUMERIC_GLYPH"
        in quality_flags
    ):
        return 0.72

    if quality_flags:
        return 0.84

    return 0.97


def _fact(
    *,
    asset_id: str,
    domain: str,
    entity_type: str,
    entity_raw: str,
    parameter: str,
    value: Any,
    unit: str | None,
    observation_date,
    region: str,
    extraction_method: str,
    quality_flags: list[str],
    evidence: list[
        FactEvidenceRef
    ],
    metadata: dict | None = None,
) -> CandidateFact | None:
    if value is None:
        return None

    return CandidateFact(
        asset_id=asset_id,
        domain=domain,
        entity_type=(
            entity_type
        ),
        entity_raw=(
            entity_raw
        ),
        entity_key=(
            _entity_key(
                entity_raw
            )
        ),
        parameter=parameter,
        value=value,
        value_text=str(
            value
        ),
        unit=unit,
        observation_date=(
            observation_date
        ),
        region=region,
        confidence=_confidence(
            quality_flags
        ),
        extraction_method=(
            extraction_method
        ),
        evidence=evidence,
        quality_flags=sorted(
            set(
                quality_flags
            )
        ),
        metadata=(
            metadata
            or {}
        ),
    )


class KazhydrometTableFactExtractor:
    """
    Domain adapter from TABLE-ROW evidence to semantic candidate facts.

    It reconstructs temporary tables from EvidenceUnits and reuses the already
    tested Kazhydromet domain parser. The original ExtractedDocument is not
    required, so the architectural direction remains:

        Evidence -> Candidate Facts
    """

    def extract(
        self,
        asset: SourceAsset,
        units: list[
            EvidenceUnit
        ],
    ) -> list[
        CandidateFact
    ]:
        (
            tables,
            row_evidence,
            table_evidence,
        ) = _reconstruct_tables(
            units
        )

        if not tables:
            return []

        document = (
            ExtractedDocument(
                asset_id=(
                    asset.asset_id
                ),
                parser_name=(
                    "evidence_table_reconstruction"
                ),
                tables=tables,
            )
        )

        result = (
            KazhydrometHydrologyExtractor()
            .extract(
                asset,
                document,
            )
        )

        facts: list[
            CandidateFact
        ] = []

        for observation in (
            result.hydrology
        ):
            evidence = _evidence_ref(
                table_id=(
                    observation
                    .source_table_id
                ),
                source_row=(
                    observation
                    .source_row
                ),
                row_evidence=(
                    row_evidence
                ),
                table_evidence=(
                    table_evidence
                ),
            )

            common = {
                "asset_id":
                asset.asset_id,

                "domain":
                "hydrology",

                "entity_type":
                "hydrological_station",

                "entity_raw":
                observation
                .station_name,

                "observation_date":
                observation
                .observation_date,

                "region":
                observation.region,

                "extraction_method":
                (
                    "kazhydromet_"
                    "table_evidence"
                ),

                "quality_flags":
                observation
                .quality_flags,

                "evidence":
                evidence,

                "metadata": {
                    "station_name_raw":
                    observation
                    .station_name_raw,

                    "source_language":
                    observation
                    .source_language,

                    "level_only_post":
                    observation
                    .level_only_post,

                    "standing_water":
                    observation
                    .standing_water,
                },
            }

            candidates = [
                _fact(
                    **common,
                    parameter=(
                        "critical_level"
                    ),
                    value=(
                        observation
                        .critical_level_cm
                    ),
                    unit="cm",
                ),
                _fact(
                    **common,
                    parameter=(
                        "water_level"
                    ),
                    value=(
                        observation
                        .water_level_cm
                    ),
                    unit="cm",
                ),
                _fact(
                    **common,
                    parameter=(
                        "water_level_change"
                    ),
                    value=(
                        observation
                        .water_level_change_cm
                    ),
                    unit="cm",
                ),
                _fact(
                    **common,
                    parameter=(
                        "discharge"
                    ),
                    value=(
                        observation
                        .discharge_m3_s
                    ),
                    unit="m3/s",
                ),
            ]

            if (
                observation
                .water_state_raw
            ):
                candidates.append(
                    _fact(
                        **common,
                        parameter=(
                            "water_state"
                        ),
                        value=(
                            observation
                            .water_state_raw
                        ),
                        unit=None,
                    )
                )

            facts.extend(
                candidate
                for candidate
                in candidates
                if candidate
                is not None
            )

        for observation in (
            result.reservoirs
        ):
            evidence = _evidence_ref(
                table_id=(
                    observation
                    .source_table_id
                ),
                source_row=(
                    observation
                    .source_row
                ),
                row_evidence=(
                    row_evidence
                ),
                table_evidence=(
                    table_evidence
                ),
            )

            common = {
                "asset_id":
                asset.asset_id,

                "domain":
                "reservoir",

                "entity_type":
                "reservoir",

                "entity_raw":
                observation
                .reservoir_name,

                "observation_date":
                observation
                .observation_date,

                "region":
                observation.region,

                "extraction_method":
                (
                    "kazhydromet_"
                    "table_evidence"
                ),

                "quality_flags":
                observation
                .quality_flags,

                "evidence":
                evidence,

                "metadata": {
                    "reservoir_name_raw":
                    observation
                    .reservoir_name_raw,

                    "source_language":
                    observation
                    .source_language,
                },
            }

            candidates = [
                _fact(
                    **common,
                    parameter=(
                        "normal_level"
                    ),
                    value=(
                        observation
                        .normal_level_m
                    ),
                    unit="m",
                ),
                _fact(
                    **common,
                    parameter=(
                        "normal_volume"
                    ),
                    value=(
                        observation
                        .normal_volume_mln_m3
                    ),
                    unit="million_m3",
                ),
                _fact(
                    **common,
                    parameter=(
                        "actual_level"
                    ),
                    value=(
                        observation
                        .actual_level_m
                    ),
                    unit="m",
                ),
                _fact(
                    **common,
                    parameter=(
                        "actual_volume"
                    ),
                    value=(
                        observation
                        .actual_volume_mln_m3
                    ),
                    unit="million_m3",
                ),
                _fact(
                    **common,
                    parameter="inflow",
                    value=(
                        observation
                        .inflow_m3_s
                    ),
                    unit="m3/s",
                ),
                _fact(
                    **common,
                    parameter="release",
                    value=(
                        observation
                        .release_m3_s
                    ),
                    unit="m3/s",
                ),
            ]

            facts.extend(
                candidate
                for candidate
                in candidates
                if candidate
                is not None
            )

        return facts
