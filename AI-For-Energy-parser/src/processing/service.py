import json
from pathlib import Path
from typing import Any

import pandas as pd

from src.extraction.models import ExtractedDocument, ExtractedTable
from src.processing.filter_engine import FilterEngine
from src.processing.models import ProcessingConfig
from src.processing.normalizer import DataFrameNormalizer
from src.processing.quality_engine import QualityEngine


class ProcessingService:
    def __init__(self):
        self.filters = FilterEngine()
        self.normalizer = DataFrameNormalizer()
        self.quality = QualityEngine()

    def table_to_dataframe(
        self,
        table: ExtractedTable,
        *,
        asset_id: str,
        add_provenance: bool = True,
    ) -> pd.DataFrame:
        rows = []

        for extracted_row in table.rows:
            row = {}

            source_row = None
            source_sheet = None
            source_table_id = table.table_id

            for idx, column in enumerate(table.columns):
                if idx < len(extracted_row):
                    extracted_value = extracted_row[idx]
                    row[column] = extracted_value.raw_value

                    locator = extracted_value.locator

                    if locator is not None:
                        if source_row is None:
                            source_row = locator.row

                        if source_sheet is None:
                            source_sheet = locator.sheet

                        if locator.table_id:
                            source_table_id = locator.table_id
                else:
                    row[column] = None

            if add_provenance:
                row["__source_asset_id"] = asset_id
                row["__source_table_id"] = source_table_id
                row["__source_sheet"] = source_sheet
                row["__source_row"] = source_row

            rows.append(row)

        columns = list(table.columns)

        if add_provenance:
            columns += [
                "__source_asset_id",
                "__source_table_id",
                "__source_sheet",
                "__source_row",
            ]

        return pd.DataFrame(
            rows,
            columns=columns,
        )

    def choose_table(
        self,
        document: ExtractedDocument,
        config: ProcessingConfig,
    ) -> ExtractedTable:
        if not document.tables:
            raise ValueError(
                "Document has no extracted tables."
            )

        if config.sheet:
            for table in document.tables:
                if table.name == config.sheet:
                    return table

            raise KeyError(
                f"Requested table/sheet '{config.sheet}' not found. "
                f"Available: {[t.name for t in document.tables]}"
            )

        if len(document.tables) == 1:
            return document.tables[0]

        return max(
            document.tables,
            key=lambda table: (
                len(table.rows)
                * max(1, len(table.columns))
            ),
        )

    def process_document(
        self,
        document: ExtractedDocument,
        config: ProcessingConfig,
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        table = self.choose_table(
            document,
            config,
        )

        df = self.table_to_dataframe(
            table,
            asset_id=document.asset_id,
            add_provenance=config.add_provenance,
        )

        input_rows = len(df)
        input_columns = len(df.columns)

        data_columns = [
            column
            for column in df.columns
            if not str(column).startswith("__")
        ]

        if config.drop_empty_rows:
            df = df.dropna(
                how="all",
                subset=data_columns,
            )

        if config.drop_empty_columns:
            empty_data_columns = [
                column
                for column in data_columns
                if df[column].isna().all()
            ]

            if empty_data_columns:
                df = df.drop(
                    columns=empty_data_columns
                )

        if config.drop_columns:
            existing = [
                column
                for column in config.drop_columns
                if column in df.columns
            ]

            df = df.drop(
                columns=existing
            )

        if config.select_columns:
            missing = [
                column
                for column in config.select_columns
                if column not in df.columns
            ]

            if missing:
                raise KeyError(
                    f"Selected columns not found: {missing}. "
                    f"Available columns: {list(df.columns)}"
                )

            selected = list(config.select_columns)

            if config.add_provenance:
                selected += [
                    column
                    for column in df.columns
                    if str(column).startswith("__source_")
                    and column not in selected
                ]

            df = df[selected].copy()

        if config.filters:
            df = self.filters.apply(
                df,
                config.filters,
            )

        df = self.normalizer.normalize(
            df,
            strings=config.normalize_strings,
            numbers=config.normalize_numbers,
            dates=config.normalize_dates,
        )

        if config.value_maps:
            df = self.quality.apply_value_maps(
                df,
                config.value_maps,
            )

        if config.freshness_rules:
            df = self.quality.apply_freshness(
                df,
                config.freshness_rules,
            )

        if config.coordinate_rules:
            df = self.quality.apply_coordinates(
                df,
                config.coordinate_rules,
            )

        if (
            config.freshness_rules
            or config.coordinate_rules
        ):
            df = self.quality.build_quality_flags(
                df
            )

        df = df.reset_index(drop=True)

        quality_counts = {}

        if "__quality_flags" in df.columns:
            quality_counts = (
                df["__quality_flags"]
                .fillna("")
                .value_counts()
                .to_dict()
            )

        stats = {
            "source_table": table.name,
            "input_rows": input_rows,
            "output_rows": len(df),
            "input_columns": input_columns,
            "output_columns": len(df.columns),
            "filters_applied": [
                rule.model_dump(mode="json")
                for rule in config.filters
            ],
            "dropped_columns": config.drop_columns,
            "selected_columns": config.select_columns,
            "value_maps": [
                rule.model_dump(mode="json")
                for rule in config.value_maps
            ],
            "freshness_rules": [
                rule.model_dump(mode="json")
                for rule in config.freshness_rules
            ],
            "coordinate_rules": [
                rule.model_dump(mode="json")
                for rule in config.coordinate_rules
            ],
            "quality_flag_counts": quality_counts,
        }

        return df, stats

    @staticmethod
    def load_config(
        path: str | Path,
    ) -> ProcessingConfig:
        data = json.loads(
            Path(path).read_text(
                encoding="utf-8"
            )
        )

        return ProcessingConfig.model_validate(
            data
        )
