from __future__ import annotations

from rich.console import Console
from rich.table import Table

from src.web_pipeline.service import WebCanonicalPipelineService


console = Console()


def run_pipeline(
    source: str,
):
    run, path = (
        WebCanonicalPipelineService()
        .run(source)
    )

    counts = {
        "VALIDATED": 0,
        "REVIEW": 0,
        "REJECTED": 0,
    }

    for item in run.validation:
        counts[item.decision] = (
            counts.get(
                item.decision,
                0,
            )
            + 1
        )

    table = Table(
        title="Web canonical pipeline"
    )

    table.add_column("Property")
    table.add_column("Value")

    values = {
        "source": run.source_name,
        "candidates": len(run.candidates),
        "validated": counts["VALIDATED"],
        "review": counts["REVIEW"],
        "rejected": counts["REJECTED"],
        "canonical_facts": len(
            run.canonical_facts
        ),
        "saved": str(path),
    }

    for key, value in values.items():
        table.add_row(
            str(key),
            str(value),
        )

    console.print(table)


def inspect_candidates(
    source: str,
    *,
    limit: int,
):
    run, _path = (
        WebCanonicalPipelineService()
        .run(source)
    )

    decisions = {
        item.candidate_id: item.decision
        for item in run.validation
    }

    table = Table(
        title="Web pipeline candidates"
    )

    for column in [
        "Subject",
        "Parameter",
        "Value",
        "Unit",
        "Date/Year",
        "Comparator",
        "Decision",
    ]:
        table.add_column(column)

    for item in run.candidates[:limit]:
        value = (
            item.value
            if item.value is not None
            else (
                item.value_text
                or ""
            )
        )

        period = (
            str(item.observed_date)
            if item.observed_date
            else (
                str(item.period_year)
                if item.period_year
                else ""
            )
        )

        table.add_row(
            item.subject_name,
            item.parameter,
            str(value),
            str(item.unit or ""),
            period,
            str(item.comparator or ""),
            decisions.get(
                item.candidate_id,
                "",
            ),
        )

    console.print(table)


def inspect_canonical(
    source: str,
    *,
    limit: int,
):
    run, _path = (
        WebCanonicalPipelineService()
        .run(source)
    )

    table = Table(
        title="Web canonical facts"
    )

    for column in [
        "Entity Key",
        "Subject",
        "Parameter",
        "Value",
        "Unit",
        "Date/Year",
        "Comparator",
    ]:
        table.add_column(column)

    for item in run.canonical_facts[:limit]:
        value = (
            item.value
            if item.value is not None
            else (
                item.value_text
                or ""
            )
        )

        period = (
            str(item.observed_date)
            if item.observed_date
            else (
                str(item.period_year)
                if item.period_year
                else ""
            )
        )

        table.add_row(
            item.entity_key,
            item.subject_name,
            item.parameter,
            str(value),
            str(item.unit or ""),
            period,
            str(item.comparator or ""),
        )

    console.print(table)
