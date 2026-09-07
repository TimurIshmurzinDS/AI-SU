from __future__ import annotations

import pandas as pd

from src.processing.models import (
    CoordinateRule,
    FreshnessRule,
    ValueMapRule,
)


class QualityEngine:
    def apply_value_maps(
        self,
        df: pd.DataFrame,
        rules: list[ValueMapRule],
    ) -> pd.DataFrame:
        result = df.copy()

        for rule in rules:
            if rule.column not in result.columns:
                raise KeyError(
                    f"Value-map column '{rule.column}' not found. "
                    f"Available columns: {list(result.columns)}"
                )

            if rule.case_sensitive:
                mapping = {
                    str(key).strip(): value
                    for key, value in rule.mapping.items()
                }

                def transform(value):
                    if pd.isna(value):
                        return None

                    key = str(value).strip()

                    if key in mapping:
                        return mapping[key]

                    return value if rule.keep_unmapped else None

            else:
                mapping = {
                    str(key).casefold().strip(): value
                    for key, value in rule.mapping.items()
                }

                def transform(value):
                    if pd.isna(value):
                        return None

                    key = str(value).casefold().strip()

                    if key in mapping:
                        return mapping[key]

                    return value if rule.keep_unmapped else None

            result[rule.output_column] = result[rule.column].map(transform)

        return result

    def apply_freshness(
        self,
        df: pd.DataFrame,
        rules: list[FreshnessRule],
    ) -> pd.DataFrame:
        result = df.copy()

        for rule in rules:
            if rule.column not in result.columns:
                raise KeyError(
                    f"Freshness column '{rule.column}' not found. "
                    f"Available columns: {list(result.columns)}"
                )

            parsed = pd.to_datetime(
                result[rule.column],
                errors="coerce",
            )

            cutoff = pd.Timestamp(rule.cutoff_date)

            statuses = pd.Series(
                rule.unknown_label,
                index=result.index,
                dtype="string",
            )

            known = parsed.notna()

            statuses.loc[
                known & (parsed >= cutoff)
            ] = rule.current_label

            statuses.loc[
                known & (parsed < cutoff)
            ] = rule.stale_label

            result[rule.output_column] = statuses

        return result

    def apply_coordinates(
        self,
        df: pd.DataFrame,
        rules: list[CoordinateRule],
    ) -> pd.DataFrame:
        result = df.copy()

        for rule in rules:
            missing = [
                column
                for column in [
                    rule.latitude_column,
                    rule.longitude_column,
                ]
                if column not in result.columns
            ]

            if missing:
                raise KeyError(
                    f"Coordinate columns missing: {missing}. "
                    f"Available columns: {list(result.columns)}"
                )

            lat = pd.to_numeric(
                result[rule.latitude_column],
                errors="coerce",
            )

            lon = pd.to_numeric(
                result[rule.longitude_column],
                errors="coerce",
            )

            valid = (
                lat.notna()
                & lon.notna()
                & lat.between(
                    rule.min_latitude,
                    rule.max_latitude,
                    inclusive="both",
                )
                & lon.between(
                    rule.min_longitude,
                    rule.max_longitude,
                    inclusive="both",
                )
            )

            result[rule.output_column] = valid

            project_bounds_given = all(
                value is not None
                for value in [
                    rule.project_min_latitude,
                    rule.project_max_latitude,
                    rule.project_min_longitude,
                    rule.project_max_longitude,
                ]
            )

            if project_bounds_given:
                project_valid = (
                    valid
                    & lat.between(
                        rule.project_min_latitude,
                        rule.project_max_latitude,
                        inclusive="both",
                    )
                    & lon.between(
                        rule.project_min_longitude,
                        rule.project_max_longitude,
                        inclusive="both",
                    )
                )

                result[
                    rule.project_flag_column
                ] = project_valid

        return result

    def build_quality_flags(
        self,
        df: pd.DataFrame,
    ) -> pd.DataFrame:
        result = df.copy()

        coordinate_columns = [
            column
            for column in result.columns
            if column.endswith("coordinates_valid")
            or column == "__coordinates_valid"
        ]

        project_bbox_columns = [
            column
            for column in result.columns
            if column.endswith("coordinates_in_project_bbox")
            or column == "__coordinates_in_project_bbox"
        ]

        freshness_columns = [
            column
            for column in result.columns
            if "freshness" in column
        ]

        flags = []

        for index in result.index:
            row_flags: list[str] = []

            for column in coordinate_columns:
                value = result.at[index, column]

                if value is False or value == False:
                    row_flags.append("INVALID_COORDINATES")

            for column in project_bbox_columns:
                value = result.at[index, column]

                if value is False or value == False:
                    row_flags.append("OUTSIDE_PROJECT_BBOX")

            for column in freshness_columns:
                value = result.at[index, column]

                if str(value).casefold() == "stale":
                    row_flags.append("STALE_SOURCE_RECORD")

                if str(value).casefold() == "unknown":
                    row_flags.append("UNKNOWN_SOURCE_DATE")

            flags.append("|".join(sorted(set(row_flags))))

        result["__quality_flags"] = flags

        return result
