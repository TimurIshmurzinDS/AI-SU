from __future__ import annotations

import json

from backend.core.config import settings

from backend.graph.client import GraphDBClient
from backend.graph.reader import GraphReader
from backend.graph.resolver import GraphEntityResolver
from backend.graph.bulk_resolver import BulkGraphEntityResolver
from backend.graph.rdf_mapper import RDFMapper
from backend.graph.ontology_registry import ontology_registry
from backend.graph.writer import GraphWriter

from backend.ingestion.parsers.excel_parser import ExcelParser

from backend.ingestion.semantic.table_sampler import TableSampler
from backend.ingestion.semantic.temporal_analyzer import TemporalPatternAnalyzer
from backend.ingestion.semantic.knowledge_builder import KnowledgeBuilder
from backend.ingestion.semantic.candidate_deduplicator import CandidateDeduplicator
from backend.ingestion.semantic.graph_resolution_bridge import GraphResolutionBridge
from backend.ingestion.semantic.graph_proposal_builder import GraphChangeProposalBuilder
from backend.ingestion.semantic.schema_manager import (
    SchemaManager,
    print_schema_audit,
)

from backend.agents.llm_agents.ingestion_agent.semantic_profiler import (
    SemanticProfiler,
)
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(
        encoding="utf-8",
        errors="replace",
    )

if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(
        encoding="utf-8",
        errors="replace",
    )


FILE_PATH = (
    settings.source_dir
    / "Hydropower.xlsx"
)


if not FILE_PATH.exists():
    raise FileNotFoundError(
        f"Hydropower.xlsx not found: {FILE_PATH}"
    )


print()
print("=" * 100)
print("REAL HYDROPOWER DRY RUN")
print("=" * 100)
print("File:", FILE_PATH)


print()
print(
    "OntologyRegistry approved concepts:",
    len(
        ontology_registry
        .approved_concepts()
    ),
)

print(
    "Legacy ontology map detected:",
    getattr(
        ontology_registry,
        "legacy_map_found",
        False,
    ),
)


parser = ExcelParser()


def call_excel_parser(
    parser,
    file_path,
):
    """
    Compatibility adapter for the current ExcelParser.

    We deliberately keep parser-specific knowledge here
    instead of changing the ingestion parser itself.
    """

    candidates = [
        "parse",
        "parse_file",
        "parse_path",
        "read",
        "read_file",
        "load",
        "load_file",
        "process",
        "process_file",
    ]

    for method_name in candidates:

        method = getattr(
            parser,
            method_name,
            None,
        )

        if not callable(method):
            continue

        print(
            "ExcelParser method:",
            method_name,
        )

        try:
            return method(
                file_path
            )

        except TypeError as first_error:
            # Some parsers expect a string path rather
            # than pathlib.Path.
            try:
                return method(
                    str(file_path)
                )

            except TypeError:
                # The method exists, but its signature is
                # different. Continue searching instead of
                # hiding the incompatibility.
                continue

    # --------------------------------------------------------
    # Callable parser object
    # --------------------------------------------------------

    if callable(parser):

        print(
            "ExcelParser method: __call__"
        )

        try:
            return parser(
                file_path
            )

        except TypeError:
            return parser(
                str(file_path)
            )

    # --------------------------------------------------------
    # Diagnostic
    # --------------------------------------------------------

    public_methods = sorted(
        name
        for name in dir(parser)
        if not name.startswith("_")
        and callable(
            getattr(
                parser,
                name,
                None,
            )
        )
    )

    raise RuntimeError(
        "Could not determine ExcelParser API. "
        "Available public methods: "
        + ", ".join(public_methods)
    )


parsed = call_excel_parser(
    parser,
    FILE_PATH,
)


# ============================================================
# Detect parser output structure
# ============================================================

if isinstance(parsed, list):
    tables = parsed

elif hasattr(parsed, "tables"):
    tables = parsed.tables

elif hasattr(parsed, "data"):
    data = parsed.data

    if isinstance(data, list):
        tables = data

    elif hasattr(data, "tables"):
        tables = data.tables

    else:
        raise RuntimeError(
            "Unsupported ExcelParser.data structure: "
            f"{type(data).__name__}"
        )

else:
    raise RuntimeError(
        "Unsupported ExcelParser result: "
        f"{type(parsed).__name__}"
    )


print(
    "Tables:",
    len(tables),
)


# ============================================================
# Components
# ============================================================

client = GraphDBClient(
    base_url=settings.graphdb_url,
    repository=settings.graphdb_repository,
)

reader = GraphReader(
    client
)

legacy_resolver = GraphEntityResolver(
    reader
)

resolver = BulkGraphEntityResolver(
    reader=reader,
    fallback_resolver=legacy_resolver,
    batch_size=250,
)

bridge = GraphResolutionBridge(
    resolver=resolver,
    rdf_mapper=RDFMapper(),
)

writer = GraphWriter(
    client
)

sampler = TableSampler(
    max_rows=12
)

profiler = SemanticProfiler()

temporal = TemporalPatternAnalyzer()

builder = KnowledgeBuilder()

deduplicator = CandidateDeduplicator()

proposal_builder = (
    GraphChangeProposalBuilder()
)

schema_manager = SchemaManager()


overall = {
    "tables": 0,
    "rows": 0,
    "entities": 0,
    "facts": 0,
    "relations": 0,
    "new_entities": 0,
    "existing_entities": 0,
    "triples": 0,
    "warnings": 0,
}


for index, table in enumerate(
    tables,
    start=1,
):

    print()
    print("#" * 100)
    print(
        f"SHEET {index}: "
        f"{getattr(table, 'name', None)}"
    )
    print("#" * 100)

    rows = getattr(
        table,
        "rows",
        [],
    )

    columns = getattr(
        table,
        "columns",
        [],
    )

    print(
        "Rows:",
        len(rows),
    )

    print(
        "Columns:",
        columns,
    )

    if not rows or not columns:
        print("SKIP")
        continue

    overall["tables"] += 1
    overall["rows"] += len(rows)

    # --------------------------------------------------------
    # Semantic profiling
    # --------------------------------------------------------

    sample = sampler.sample(
        table,
        filename=FILE_PATH.name,
    )

    print()
    print("=" * 100)
    print("SEMANTIC PROFILER")
    print("=" * 100)

    profile = profiler.profile(
        sample
    )

    print(
        "Domain:",
        profile.source.domain,
    )

    print(
        "Topic:",
        profile.source.topic,
    )

    print(
        "Table kind:",
        profile.table_kind,
    )

    print(
        "Primary entity:",
        profile.primary_entity_type,
    )

    print(
        "Confidence:",
        profile.confidence,
    )

    print()
    print("COLUMNS")

    for column in profile.columns:
        print(
            column.column,
            "=>",
            column.role.value,
            "| concept=",
            column.concept,
            "| kind=",
            column.knowledge_kind.value,
            "| target=",
            column.target_entity_type,
            "| predicate=",
            column.predicate,
            "| unit=",
            column.unit,
            "| confidence=",
            column.confidence,
        )

    if profile.ontology_extensions_required:
        print()
        print("ONTOLOGY EXTENSIONS")

        for item in (
            profile
            .ontology_extensions_required
        ):
            print(
                "-",
                item,
            )

    if profile.warnings:
        print()
        print("PROFILER WARNINGS")

        for warning in profile.warnings:
            print(
                "-",
                warning,
            )

    # --------------------------------------------------------
    # Schema audit
    # --------------------------------------------------------

    schema_audit = schema_manager.audit_profile(
        profile
    )

    print_schema_audit(
        schema_audit
    )

    # --------------------------------------------------------
    # Temporal refinement
    # --------------------------------------------------------

    refined = temporal.refine(
        table=table,
        profile=profile,
    )

    # --------------------------------------------------------
    # Knowledge builder
    # --------------------------------------------------------

    raw_batch = builder.build(
        table=table,
        profile=refined,
        filename=FILE_PATH.name,
    )

    canonical = (
        deduplicator
        .deduplicate(
            raw_batch
        )
    )

    print()
    print("=" * 100)
    print("CANONICAL KNOWLEDGE")
    print("=" * 100)

    print(
        "Entities:",
        len(canonical.entities),
    )

    print(
        "Facts:",
        len(canonical.facts),
    )

    print(
        "Relations:",
        len(canonical.relations),
    )

    print(
        "Warnings:",
        len(canonical.warnings),
    )

    overall["entities"] += len(
        canonical.entities
    )

    overall["facts"] += len(
        canonical.facts
    )

    overall["relations"] += len(
        canonical.relations
    )

    overall["warnings"] += len(
        canonical.warnings
    )

    # --------------------------------------------------------
    # GraphDB resolution
    # --------------------------------------------------------

    print()
    print("=" * 100)
    print("GRAPHDB RESOLUTION")
    print("=" * 100)

    entity_labels = [
        entity.label
        for entity in canonical.entities
        if getattr(entity, "label", None)
    ]

    print(
        "Preparing bulk entity resolution..."
    )

    resolver.prepare(
        entity_labels
    )

    print(
        "Bulk resolver stats:",
        resolver.stats(),
    )

    resolved = bridge.resolve(
        canonical
    )

    for entity in resolved.entities:

        status = (
            "EXISTING"
            if entity.existing
            else "NEW"
        )

        print(
            f"[{status}]",
            entity.entity_type,
            "|",
            entity.label,
        )

        print(
            " URI:",
            entity.uri,
        )

        print(
            " method:",
            entity.resolver_method,
            "| score:",
            entity.resolver_score,
        )

    # --------------------------------------------------------
    # Graph proposal
    # --------------------------------------------------------

    proposal = proposal_builder.build(
        resolved
    )

    print()
    print("=" * 100)
    print("GRAPH PROPOSAL")
    print("=" * 100)

    print(
        "New resources:",
        len(proposal.new_entities),
    )

    print(
        "Existing resources:",
        len(proposal.existing_entities),
    )

    print(
        "Triples:",
        len(proposal.triples),
    )

    print(
        "Warnings:",
        len(proposal.warnings),
    )

    if proposal.warnings:

        from collections import Counter

        warning_counter = Counter(
            proposal.warnings
        )

        print()
        print(
            "Unique warning types:",
            len(
                warning_counter
            ),
        )

        print(
            "Total warnings:",
            sum(
                warning_counter.values()
            ),
        )

        print()
        print(
            "TOP WARNING TYPES"
        )

        for warning, count in (
            warning_counter
            .most_common(30)
        ):
            print(
                f"  [{count:6d}]",
                warning,
            )

    overall["new_entities"] += len(
        proposal.new_entities
    )

    overall["existing_entities"] += len(
        proposal.existing_entities
    )

    overall["triples"] += len(
        proposal.triples
    )

    overall["warnings"] += len(
        proposal.warnings
    )

    # --------------------------------------------------------
    # DRY-RUN SPARQL ONLY
    # --------------------------------------------------------

    graph_uri = (
        "http://ai-energy.kz/"
        f"graph/dry-run/"
        f"hydropower-{index}"
    )

    sparql = writer.preview_proposal(
        proposal=proposal,
        graph_uri=graph_uri,
    )

    print()
    print("=" * 100)
    print("SPARQL PREVIEW")
    print("=" * 100)

    limit = 8000

    print(
        sparql[:limit]
    )

    if len(sparql) > limit:
        print()
        print(
            "... PREVIEW TRUNCATED ..."
        )

        print(
            "SPARQL length:",
            len(sparql),
        )


print()
print("=" * 100)
print("FINAL REAL HYDROPOWER DRY-RUN SUMMARY")
print("=" * 100)

for key, value in overall.items():
    print(
        f"{key:20s}: {value}"
    )


print()
print(
    "NO GRAPHDB UPDATE WAS EXECUTED."
)
