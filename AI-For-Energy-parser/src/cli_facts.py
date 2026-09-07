from collections import Counter

from rich.console import Console
from rich.table import Table

from src.facts.adapters.registry import (
    SourceFactAdapterRegistry,
)
from src.facts.service import (
    CandidateFactService,
)
from src.facts.store import (
    CandidateFactStore,
)


console = Console()


def show_extractors():
    table = Table(
        title="Fact extraction registry"
    )

    table.add_column(
        "Layer"
    )
    table.add_column(
        "Extractor"
    )
    table.add_column(
        "Mode"
    )

    generic = [
        (
            "metadata",
            "MetadataFactExtractor",
            "generic",
        ),
        (
            "text",
            "TextFactExtractor",
            (
                "native + OCR + "
                "reconstructed OCR"
            ),
        ),
        (
            "text",
            "FactCorroborator",
            (
                "unique exact "
                "cross-evidence confirmation"
            ),
        ),
        (
            "table",
            "GenericTableFactExtractor",
            "fallback for unknown sources",
        ),
        (
            "record",
            "RecordFactExtractor",
            "generic JSON/XML/API",
        ),
        (
            "spatial",
            "SpatialFactExtractor",
            "generic GeoJSON/GIS",
        ),
    ]

    for row in generic:
        table.add_row(
            *row
        )

    for adapter in (
        SourceFactAdapterRegistry()
        .describe()
    ):
        table.add_row(
            "table/domain",
            adapter["name"],
            (
                "source adapter, "
                f"priority="
                f"{adapter['priority']}"
            ),
        )

    console.print(
        table
    )


def build_asset(
    asset_id: str,
):
    service = (
        CandidateFactService()
    )

    (
        facts,
        outputs,
        channel_stats,
        warnings,
        pending,
    ) = service.build_asset(
        asset_id
    )

    summary = Table(
        title="Candidate build summary"
    )

    summary.add_column(
        "Property"
    )
    summary.add_column(
        "Value"
    )

    values = {
        "facts":
        len(facts),

        "adapter":
        (
            channel_stats.get(
                "matched_adapter"
            )
            or "generic"
        ),

        "table_mode":
        channel_stats.get(
            "table_mode"
        ),

        "facts_by_channel":
        channel_stats.get(
            "facts_by_channel"
        ),

        "text_reconstruction":
        channel_stats.get(
            "text_reconstruction"
        ),

        "corroboration":
        channel_stats.get(
            "corroboration"
        ),

        "entity_repair":
        channel_stats.get(
            "entity_repair"
        ),

        "pending_channels":
        pending,

        "warnings":
        warnings,

        "path":
        outputs[0],
    }

    for key, value in (
        values.items()
    ):
        summary.add_row(
            str(key),
            str(value),
        )

    console.print(
        summary
    )


def build_source(
    source_name: str,
):
    results = (
        CandidateFactService()
        .build_source(
            source_name
        )
    )

    table = Table(
        title="Candidate fact build"
    )

    for column in [
        "Status",
        "Region",
        "Date",
        "Facts",
        "Meta",
        "Table",
        "Text",
        "Recon",
        "Corrob",
        "Ambig",
        "Repair",
        "Entities",
        "Record",
        "Spatial",
        "Adapter",
        "OCR?",
        "Asset",
    ]:
        table.add_column(
            column
        )

    for item in results:
        table.add_row(
            item["status"],
            item["region"],
            item["date"],
            str(
                item["facts"]
            ),
            str(
                item[
                    "metadata_facts"
                ]
            ),
            str(
                item[
                    "table_facts"
                ]
            ),
            str(
                item[
                    "text_facts"
                ]
            ),
            str(
                item[
                    "reconstructed"
                ]
            ),
            str(
                item[
                    "corroborated"
                ]
            ),
            str(
                item[
                    "ambiguous"
                ]
            ),
            str(
                item.get(
                    "entity_repair_status",
                    "",
                )
            ),
            str(
                item.get(
                    "repaired_entities",
                    0,
                )
            ),
            str(
                item[
                    "record_facts"
                ]
            ),
            str(
                item[
                    "spatial_facts"
                ]
            ),
            item[
                "adapter"
            ],
            (
                "YES"
                if item["ocr"]
                else ""
            ),
            item[
                "asset_id"
            ],
        )

    console.print(
        table
    )


def inspect_facts(
    asset_id: str,
    *,
    limit: int = 30,
):
    facts = (
        CandidateFactStore()
        .load(
            asset_id
        )
    )

    methods = Counter(
        fact.extraction_method
        for fact
        in facts
    )

    corroborated = sum(
        any(
            flag.startswith(
                "CORROBORATED_BY_"
            )
            for flag
            in fact.quality_flags
        )
        for fact
        in facts
    )

    console.print(
        f"\n[bold]Methods:[/bold] "
        f"{dict(methods)}"
        f"\n[bold]Corroborated facts:[/bold] "
        f"{corroborated}\n"
    )

    table = Table(
        title="Stored candidate facts"
    )

    for column in [
        "Domain",
        "Entity",
        "Parameter",
        "Value",
        "Unit",
        "Date",
        "Confidence",
        "Status",
        "Method",
        "Flags",
        "Evidence",
    ]:
        table.add_column(
            column
        )

    for fact in facts[
        :limit
    ]:
        table.add_row(
            fact.domain,
            str(
                fact.entity_raw
                or ""
            ),
            fact.parameter,
            str(
                fact.value
            ),
            str(
                fact.unit
                or ""
            ),
            str(
                fact.observation_date
                or ""
            ),
            f"{fact.confidence:.3f}",
            fact.status,
            fact.extraction_method,
            ",".join(
                fact.quality_flags
            ),
            str(
                len(
                    fact.evidence
                )
            ),
        )

    console.print(
        table
    )
