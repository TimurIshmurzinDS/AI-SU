from __future__ import annotations

from collections import Counter

from rich.console import Console
from rich.table import Table

from src.canonical.entity_registry import (
    EntityRegistry,
)
from src.semantics.adapters.registry import (
    SemanticAdapterRegistry,
)
from src.semantics.service import (
    SemanticService,
)
from src.semantics.store import (
    SemanticStore,
)


console = Console()


def adapters():
    rows = (
        SemanticAdapterRegistry()
        .describe()
    )

    table = Table(
        title="Semantic adapters"
    )

    table.add_column(
        "Source"
    )
    table.add_column(
        "Adapter"
    )
    table.add_column(
        "Priority"
    )

    for row in rows:
        table.add_row(
            str(
                row["source"]
            ),
            str(
                row["adapter"]
            ),
            str(
                row["priority"]
            ),
        )

    console.print(
        table
    )


def build_source(
    source_name: str,
):
    stats = (
        SemanticService()
        .build_source(
            source_name
        )
    )

    table = Table(
        title="Semantic canonical build"
    )

    table.add_column(
        "Property"
    )
    table.add_column(
        "Value"
    )

    for key, value in (
        stats.items()
    ):
        if key == "manifest":
            continue

        table.add_row(
            str(key),
            str(value),
        )

    console.print(
        table
    )


def inspect_relations(
    *,
    limit: int = 50,
):
    store = (
        SemanticStore()
    )

    relations = (
        store.load_relations()
    )

    assertions = (
        store.load_assertions()
    )

    entity_map = {
        entity.entity_id:
        entity
        for entity
        in EntityRegistry()
        .all()
    }

    assertion_counts = Counter(
        assertion.relation_id
        for assertion
        in assertions
    )

    predicate_counts = Counter(
        relation.predicate
        for relation
        in relations
    )

    console.print(
        "\n[bold]Relations:[/bold] "
        f"{len(relations)}"
        "\n[bold]Assertions:[/bold] "
        f"{len(assertions)}"
        "\n[bold]Predicates:[/bold] "
        f"{dict(predicate_counts)}\n"
    )

    table = Table(
        title="Canonical semantic relations"
    )

    for column in [
        "Relation ID",
        "Subject",
        "Subject type",
        "Predicate",
        "Object",
        "Object type",
        "Assertions",
        "Status",
    ]:
        table.add_column(
            column
        )

    for relation in (
        relations[
            :limit
        ]
    ):
        subject = entity_map.get(
            relation
            .subject_entity_id
        )

        obj = entity_map.get(
            relation
            .object_entity_id
        )

        table.add_row(
            relation.relation_id,
            (
                subject.canonical_name
                if subject
                else relation
                .subject_entity_id
            ),
            (
                subject.entity_type
                if subject
                else ""
            ),
            relation.predicate,
            (
                obj.canonical_name
                if obj
                else relation
                .object_entity_id
            ),
            (
                obj.entity_type
                if obj
                else ""
            ),
            str(
                assertion_counts[
                    relation.relation_id
                ]
            ),
            relation.status,
        )

    console.print(
        table
    )


def inspect_assertions(
    *,
    limit: int = 50,
):
    store = (
        SemanticStore()
    )

    assertions = (
        store.load_assertions()
    )

    table = Table(
        title="Semantic assertions"
    )

    for column in [
        "Assertion ID",
        "Relation ID",
        "Source",
        "Asset",
        "Confidence",
        "Evidence",
        "Method",
        "Source text",
    ]:
        table.add_column(
            column
        )

    for assertion in (
        assertions[
            :limit
        ]
    ):
        table.add_row(
            assertion.assertion_id,
            assertion.relation_id,
            str(
                assertion.source_name
                or ""
            ),
            assertion.asset_id,
            f"{assertion.confidence:.3f}",
            str(
                len(
                    assertion
                    .evidence_ids
                )
            ),
            assertion.extraction_method,
            str(
                assertion.source_text
                or ""
            ),
        )

    console.print(
        table
    )
