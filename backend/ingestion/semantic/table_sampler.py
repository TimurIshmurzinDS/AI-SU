from __future__ import annotations

from typing import Any

from backend.ingestion.schemas import (
    TableData,
)

from .schemas import (
    TableSample,
)


class TableSampler:
    """
    Creates a small but representative sample
    for the LLM semantic profiler.

    We do not send entire large tables to the LLM.
    """

    def __init__(
        self,
        max_rows: int = 12,
    ):
        self.max_rows = max_rows

    @staticmethod
    def _infer_value_type(
        values: list[Any],
    ) -> str:

        non_null = [
            value
            for value in values
            if value is not None
            and value != ""
        ]

        if not non_null:
            return "unknown"

        type_names = {
            type(value).__name__
            for value in non_null
        }

        if type_names <= {
            "int",
        }:
            return "integer"

        if type_names <= {
            "int",
            "float",
        }:
            return "number"

        if type_names <= {
            "bool",
        }:
            return "boolean"

        return "string"

    def sample(
        self,
        table: TableData,
        filename: str | None = None,
    ) -> TableSample:

        rows = table.rows

        if not rows:
            return TableSample(
                filename=filename,
                sheet_name=table.name,
                columns=table.columns,
                rows=[],
                total_rows=0,
            )

        # ----------------------------------------------------
        # Representative rows
        #
        # Beginning + middle + ending.
        # This is better than simply taking first N rows.
        # ----------------------------------------------------

        total = len(rows)

        if total <= self.max_rows:
            selected = rows

        else:
            head_count = (
                self.max_rows // 3
            )

            tail_count = (
                self.max_rows // 3
            )

            middle_count = (
                self.max_rows
                - head_count
                - tail_count
            )

            middle_start = max(
                0,
                (total // 2)
                - (middle_count // 2),
            )

            selected = (
                rows[:head_count]
                +
                rows[
                    middle_start:
                    middle_start
                    + middle_count
                ]
                +
                rows[
                    total - tail_count:
                ]
            )

        # ----------------------------------------------------
        # Infer simple datatypes
        # ----------------------------------------------------

        inferred_dtypes = {}

        for column in table.columns:

            values = [
                row.get(column)
                for row in selected
            ]

            inferred_dtypes[column] = (
                self._infer_value_type(
                    values
                )
            )

        return TableSample(
            filename=filename,
            sheet_name=table.name,
            columns=table.columns,
            inferred_dtypes=(
                inferred_dtypes
            ),
            rows=selected,
            total_rows=total,
        )
