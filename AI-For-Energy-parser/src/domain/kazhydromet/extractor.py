from __future__ import annotations

import re
from typing import Iterable

from src.domain.kazhydromet.models import (
    HydrologyObservation,
    KazhydrometExtractionResult,
    ReservoirObservation,
)
from src.extraction.models import (
    ExtractedDocument,
    ExtractedTable,
    ExtractedValue,
)
from src.ingestion.models import SourceAsset


WS_RE = re.compile(r"\s+")


def normalize_text(value) -> str:
    if value is None:
        return ""

    return WS_RE.sub(
        " ",
        str(value)
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("\xa0", " "),
    ).strip()


def normalize_header(value) -> str:
    return (
        normalize_text(value)
        .casefold()
        .replace("ё", "е")
        .replace("³", "3")
        .replace("м³", "м3")
        .replace("±", "+-")
    )


def parse_number(value) -> float | None:
    """
    Conservative numeric parser.

    We deliberately DO NOT guess heavily corrupted PDF glyphs. Wrong hydrology
    numbers are worse than missing values. Ambiguous values remain null and get
    quality flags downstream.
    """
    if value is None:
        return None

    if isinstance(
        value,
        (int, float),
    ):
        try:
            return float(value)
        except Exception:
            return None

    text = normalize_text(value)

    if not text:
        return None

    if text in {
        "-",
        "—",
        "/",
        "–",
        "...",
    }:
        return None

    text = (
        text
        .replace(",", ".")
        .replace("−", "-")
        .replace("–", "-")
    )

    # Exact / nearly exact numeric cell only. Do not harvest random digits from
    # corrupted text such as "Jt4" because that silently creates bad facts.
    match = re.fullmatch(
        r"\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*",
        text,
    )

    if not match:
        return None

    try:
        return float(
            match.group(1)
        )
    except ValueError:
        return None


def clean_station_name(
    raw: str,
) -> tuple[
    str,
    bool,
    bool,
]:
    raw = normalize_text(raw)

    level_only = (
        "**" in raw
        and "***" not in raw
    )

    standing_water = (
        "***" in raw
    )

    cleaned = (
        raw
        .replace("***", "")
        .replace("**", "")
        .strip()
        .rstrip(".")
        .strip()
    )

    return (
        cleaned,
        level_only,
        standing_water,
    )


def clean_reservoir_name(
    raw: str,
) -> str:
    return (
        normalize_text(raw)
        .strip()
        .rstrip("*")
        .rstrip(".")
        .strip()
    )


RU_TOKENS = {
    "название",
    "уровень воды",
    "расход воды",
    "приток",
    "сброс",
    "водохранилищ",
}

KK_TOKENS = {
    "атауы",
    "су деңгейі",
    "су өтімі",
    "нақты ағын",
    "төгім",
    "су қоймалары",
}


def detect_language(
    table: ExtractedTable,
) -> str | None:
    text = " ".join(
        normalize_header(
            header
        )
        for header
        in table.columns
    )

    ru_score = sum(
        token in text
        for token
        in RU_TOKENS
    )

    kk_score = sum(
        token in text
        for token
        in KK_TOKENS
    )

    if ru_score > kk_score:
        return "ru"

    if kk_score > ru_score:
        return "kk"

    # For the current bilingual Kazhydromet bulletin, Russian is normally the
    # second page. This is only a provenance hint, not a classifier requirement.
    if (
        table.locator
        and table.locator.page == 2
    ):
        return "ru"

    if (
        table.locator
        and table.locator.page == 1
    ):
        return "kk"

    return None


def _header_text(
    table: ExtractedTable,
) -> str:
    return " | ".join(
        normalize_header(column)
        for column
        in table.columns
    )


def _cell_value(
    row: list[
        ExtractedValue
    ],
    index: int,
):
    if (
        index
        >= len(row)
    ):
        return None

    return row[
        index
    ].raw_value


def _numeric_density(
    table: ExtractedTable,
    *,
    start_column: int = 1,
) -> float:
    tested = 0
    numeric = 0

    for row in table.rows[:50]:
        for value in row[
            start_column:
        ]:
            raw = value.raw_value

            if raw in (
                None,
                "",
                "-",
                "—",
            ):
                continue

            tested += 1

            if (
                parse_number(raw)
                is not None
            ):
                numeric += 1

    if tested == 0:
        return 0.0

    return numeric / tested


def _mountain_river_layout(
    table: ExtractedTable,
) -> dict[str, int] | None:
    """Return the column map used by current mountain-river DOCX bulletins.

    These bulletins are wider than the legacy 5--7 column regional tables and
    use a second header row for the current-day values.  Matching named parent
    columns keeps the adapter deterministic while avoiding positional parsing
    of unrelated wide tables.
    """
    headers = [
        normalize_header(column)
        .replace(" ", "")
        for column in table.columns
    ]

    def find(*needles: str) -> int | None:
        for index, header in enumerate(headers):
            if any(needle in header for needle in needles):
                return index
        return None

    river = find("река")
    station = find("пункт")
    critical = find("опасныйуровень")
    level_parent = find("уровеньводы")
    discharge_parent = find("расходводы")
    change = find("изменениеуровня")

    if None in {
        river,
        station,
        level_parent,
        discharge_parent,
        change,
    }:
        return None

    # The current 08:00 value is the column immediately after each grouped
    # parent header (average/max/current in the first data row).
    level = int(level_parent) + 1
    discharge = int(discharge_parent) + 2
    if max(level, discharge, int(change)) >= len(table.columns):
        return None

    return {
        "river": int(river),
        "station": int(station),
        # Older mountain-river bulletins do not carry a dangerous-level
        # column.  An out-of-range index is intentionally read as missing;
        # the remaining named columns retain the same deterministic layout.
        "critical": int(critical) if critical is not None else len(table.columns),
        "level": level,
        "discharge": discharge,
        "change": int(change),
    }


def _reservoir_storage_layout(
    table: ExtractedTable,
) -> dict[str, int] | None:
    """Recognize the DOCX table comparing current reservoir storage by year.

    The merged Word header is emitted as five generic columns.  Its first two
    rows still provide a deterministic signature: full capacity, date, and
    the current/previous-year volumes.  This is not a hydrological-post table.
    """
    if len(table.columns) != 5 or len(table.rows) < 3:
        return None

    header = _header_text(table)
    row0 = [normalize_header(_cell_value(table.rows[0], i)) for i in range(5)]
    row1 = [normalize_header(_cell_value(table.rows[1], i)) for i in range(5)]
    signature = " | ".join([header, *row0, *row1])
    if not (
        "водохранилищ" in signature
        and "полный объем" in signature
        and "дата" in signature
    ):
        return None

    return {
        "name": 0,
        "normal_volume": 1,
        "date": 2,
        "actual_volume": 3,
    }


def is_hydrology_table(
    table: ExtractedTable,
) -> bool:
    if _reservoir_storage_layout(table) is not None:
        return False

    if _mountain_river_layout(table) is not None:
        return True

    text = _header_text(
        table
    )

    station = (
        "гидрологическ" in text
        or "гидрологиялық" in text
        or "бекеттердің атауы" in text
    )

    level = (
        "уровень воды" in text
        or "су деңгейі" in text
    )

    discharge = (
        "расход" in text
        or "су өтімі" in text
    )

    if (
        station
        and level
        and discharge
        and len(
            table.columns
        ) >= 5
    ):
        return True

    # Broken embedded fonts can make headers unreadable while numeric cells and
    # geometry are still usable. Use a conservative structural signature.
    column_count = len(
        table.columns
    )

    row_count = len(
        table.rows
    )

    density = _numeric_density(
        table
    )

    return (
        5 <= column_count <= 7
        and row_count >= 8
        and density >= 0.40
    )


def is_reservoir_table(
    table: ExtractedTable,
) -> bool:
    if _reservoir_storage_layout(table) is not None:
        return True

    text = _header_text(
        table
    )

    # Never allow an explicitly recognizable hydrology table to fall through
    # into the broad structural reservoir heuristic.
    explicit_hydrology = (
        ("гидрологическ" in text or "гидрологиялық" in text or "бекеттердің атауы" in text)
        and ("уровень воды" in text or "су деңгейі" in text)
        and ("расход" in text or "су өтімі" in text)
    )

    if explicit_hydrology:
        return False

    has_name = (
        "название" in text
        or "атауы" in text
    )

    has_volume = (
        "объем" in text
        or "көлем" in text
    )

    has_flow = (
        "приток" in text
        or "нақты ағын" in text
        or "сброс" in text
        or "төгім" in text
    )

    if (
        has_name
        and has_volume
        and has_flow
        and len(
            table.columns
        ) >= 6
    ):
        return True

    column_count = len(
        table.columns
    )

    row_count = len(
        table.rows
    )

    density = _numeric_density(
        table
    )

    return (
        6 <= column_count <= 8
        and 1 <= row_count <= 7
        and density >= 0.40
    )


def _row_locator(
    row: list[
        ExtractedValue
    ],
):
    for value in row:
        if (
            value.locator
            is not None
        ):
            return (
                value.locator
            )

    return None


def _best_tables(
    tables: Iterable[
        ExtractedTable
    ],
) -> list[
    ExtractedTable
]:
    """
    Kazhydromet bulletins are commonly bilingual: page 1 KK, page 2 RU.
    Layout extraction therefore yields duplicate table families.

    Choose ONE page group per family instead of merging both. If several
    fragments belong to the same selected page, keep all of them.
    """
    tables = list(tables)

    if len(tables) <= 1:
        return tables

    by_page = {}

    for table in tables:
        page = (
            table.locator.page
            if table.locator
            and table.locator.page
            else 0
        )

        by_page.setdefault(
            page,
            [],
        ).append(table)

    if len(by_page) <= 1:
        return tables

    def page_score(item):
        page, group = item

        total_rows = sum(
            len(table.rows)
            for table in group
        )

        density = sum(
            _numeric_density(table)
            for table in group
        )

        header_text = " ".join(
            _header_text(table)
            for table in group
        )

        semantic_hits = sum(
            token in header_text
            for token in [
                "уровень воды",
                "расход",
                "приток",
                "сброс",
                "объем",
                "название",
            ]
        )

        # Tiny page preference for page 2 only resolves otherwise equal
        # bilingual copies; data quality and completeness dominate.
        return (
            semantic_hits * 1000
            + density * 100
            + total_rows
            + page * 0.001
        )

    _, selected = max(
        by_page.items(),
        key=page_score,
    )

    return selected


class KazhydrometHydrologyExtractor:
    def extract(
        self,
        asset: SourceAsset,
        document: ExtractedDocument,
    ) -> KazhydrometExtractionResult:
        if (
            asset.publication_date
            is None
        ):
            raise ValueError(
                f"Kazhydromet asset {asset.asset_id} "
                "has no publication_date."
            )

        region = (
            asset.region_hint
            or "unknown"
        )

        result = (
            KazhydrometExtractionResult(
                asset_id=(
                    asset.asset_id
                ),
                publication_date=(
                    asset.publication_date
                ),
                region=region,
            )
        )

        hydrology_tables = (
            _best_tables(
                [
                    table
                    for table
                    in document.tables
                    if is_hydrology_table(
                        table
                    )
                ]
            )
        )

        reservoir_tables = (
            _best_tables(
                [
                    table
                    for table
                    in document.tables
                    if is_reservoir_table(
                        table
                    )
                ]
            )
        )

        if not hydrology_tables:
            result.warnings.append(
                "NO_HYDROLOGY_TABLE_FOUND"
            )

        if not reservoir_tables:
            result.warnings.append(
                "NO_RESERVOIR_TABLE_FOUND"
            )

        source_page_url = (
            asset.metadata.get(
                "source_page_url"
            )
        )

        hydrology_by_signature = {}

        for table in hydrology_tables:
            language = (
                detect_language(
                    table
                )
            )

            mountain_layout = _mountain_river_layout(table)

            for row in table.rows:
                if not row:
                    continue

                if mountain_layout is not None:
                    river_name = normalize_text(
                        _cell_value(row, mountain_layout["river"])
                    )
                    station_point = normalize_text(
                        _cell_value(row, mountain_layout["station"])
                    )
                    raw_name = " — ".join(
                        part for part in (river_name, station_point) if part
                    )
                    numeric_indexes = {
                        "critical": mountain_layout["critical"],
                        "level": mountain_layout["level"],
                        "change": mountain_layout["change"],
                        "discharge": mountain_layout["discharge"],
                    }
                else:
                    raw_name = normalize_text(_cell_value(row, 0))
                    numeric_indexes = {
                        "critical": 1,
                        "level": 2,
                        "change": 3,
                        "discharge": 4,
                    }

                if not raw_name:
                    continue

                (
                    station_name,
                    level_only,
                    standing_water,
                ) = clean_station_name(
                    raw_name
                )

                critical = (
                    parse_number(
                        _cell_value(
                            row,
                            numeric_indexes["critical"],
                        )
                    )
                )

                level = (
                    parse_number(
                        _cell_value(
                            row,
                            numeric_indexes["level"],
                        )
                    )
                )

                change = (
                    parse_number(
                        _cell_value(
                            row,
                            numeric_indexes["change"],
                        )
                    )
                )

                discharge = (
                    parse_number(
                        _cell_value(
                            row,
                            numeric_indexes["discharge"],
                        )
                    )
                )

                water_state = (
                    normalize_text(
                        _cell_value(
                            row,
                            5,
                        )
                    )
                    if mountain_layout is None and len(row) > 5
                    else ""
                )

                if water_state in {
                    "",
                    "-",
                    "—",
                    "/",
                }:
                    water_state = None

                # Require enough numeric structure to avoid header/footer rows.
                numeric_count = sum(
                    value is not None
                    for value in [
                        critical,
                        level,
                        change,
                        discharge,
                    ]
                )

                if numeric_count < 2:
                    continue

                flags = []

                raw_numeric_cells = [
                    _cell_value(row, numeric_indexes[name])
                    for name in ("critical", "level", "change", "discharge")
                ]

                parsed_numeric_cells = [
                    critical,
                    level,
                    change,
                    discharge,
                ][
                    :len(
                        raw_numeric_cells
                    )
                ]

                for raw_cell, parsed_cell in zip(
                    raw_numeric_cells,
                    parsed_numeric_cells,
                ):
                    if (
                        raw_cell
                        not in (
                            None,
                            "",
                            "-",
                            "—",
                            "/",
                        )
                        and parsed_cell
                        is None
                    ):
                        flags.append(
                            "CORRUPT_NUMERIC_GLYPH"
                        )
                        break

                if level is None:
                    flags.append(
                        "MISSING_WATER_LEVEL"
                    )

                if (
                    not level_only
                    and not standing_water
                    and discharge is None
                ):
                    flags.append(
                        "MISSING_DISCHARGE"
                    )

                locator = (
                    _row_locator(
                        row
                    )
                )

                observation = (
                    HydrologyObservation(
                        observation_date=(
                            asset.publication_date
                        ),
                        region=region,
                        station_name_raw=(
                            raw_name
                        ),
                        station_name=(
                            station_name
                        ),
                        critical_level_cm=(
                            critical
                        ),
                        water_level_cm=(
                            level
                        ),
                        water_level_change_cm=(
                            change
                        ),
                        discharge_m3_s=(
                            discharge
                        ),
                        water_state_raw=(
                            water_state
                        ),
                        level_only_post=(
                            level_only
                        ),
                        standing_water=(
                            standing_water
                        ),
                        source_language=(
                            language
                        ),
                        source_asset_id=(
                            asset.asset_id
                        ),
                        source_url=(
                            asset.source_url
                        ),
                        source_page_url=(
                            source_page_url
                        ),
                        source_page=(
                            locator.page
                            if locator
                            else None
                        ),
                        source_table_id=(
                            locator.table_id
                            if locator
                            else table.table_id
                        ),
                        source_row=(
                            locator.row
                            if locator
                            else None
                        ),
                        extraction_method=(
                            str(
                                table.metadata.get(
                                    "extraction_method",
                                    "pdf_table",
                                )
                            )
                        ),
                        quality_flags=(
                            sorted(
                                set(flags)
                            )
                        ),
                    )
                )

                # Numeric signature intentionally ignores localized station text.
                # KK and RU pages carry the same measurements.
                signature = (
                    *((station_name.casefold(),) if mountain_layout is not None else ()),
                    critical,
                    level,
                    change,
                    discharge,
                )

                existing = (
                    hydrology_by_signature
                    .get(signature)
                )

                if (
                    existing is None
                    or (
                        observation.source_page
                        or 0
                    ) > (
                        existing.source_page
                        or 0
                    )
                ):
                    hydrology_by_signature[
                        signature
                    ] = observation

        result.hydrology = list(
            hydrology_by_signature
            .values()
        )

        reservoir_by_signature = {}

        for table in reservoir_tables:
            language = (
                detect_language(
                    table
                )
            )

            storage_layout = _reservoir_storage_layout(table)

            for row in table.rows:
                if not row:
                    continue

                raw_name = (
                    normalize_text(
                        _cell_value(
                            row,
                            storage_layout["name"] if storage_layout else 0,
                        )
                    )
                )

                if not raw_name:
                    continue

                if storage_layout:
                    values = [
                        None,
                        parse_number(_cell_value(row, storage_layout["normal_volume"])),
                        None,
                        parse_number(_cell_value(row, storage_layout["actual_volume"])),
                        None,
                        None,
                    ]
                else:
                    values = [
                        parse_number(
                            _cell_value(
                                row,
                                index,
                            )
                        )
                        for index
                        in range(
                            1,
                            min(
                                7,
                                len(row),
                            ),
                        )
                    ]

                while (
                    len(values)
                    < 6
                ):
                    values.append(
                        None
                    )

                (
                    normal_level,
                    normal_volume,
                    actual_level,
                    actual_volume,
                    inflow,
                    release,
                ) = values[:6]

                numeric_count = sum(
                    value is not None
                    for value in values[:6]
                )

                if numeric_count < 2:
                    continue

                flags = []

                if storage_layout:
                    observed_day_month = normalize_text(
                        _cell_value(row, storage_layout["date"])
                    ).lstrip("0")
                    expected_day_month = asset.publication_date.strftime("%d.%m").lstrip("0")
                    if observed_day_month != expected_day_month:
                        # A year-comparison row is safe only when its explicit
                        # day/month agrees with the source publication date.
                        continue

                if (
                    actual_level is None
                    and actual_volume is None
                ):
                    flags.append(
                        "MISSING_ACTUAL_"
                        "RESERVOIR_STATE"
                    )

                raw_numeric_cells = (
                    [
                        _cell_value(row, storage_layout["normal_volume"]),
                        _cell_value(row, storage_layout["actual_volume"]),
                    ]
                    if storage_layout
                    else [
                        _cell_value(row, i)
                        for i in range(
                            1,
                            min(
                                7,
                                len(row),
                            ),
                        )
                    ]
                )

                parsed_numeric_cells = (
                    [normal_volume, actual_volume]
                    if storage_layout
                    else values
                )
                for raw_cell, parsed_cell in zip(
                    raw_numeric_cells,
                    parsed_numeric_cells,
                ):
                    if (
                        raw_cell
                        not in (
                            None,
                            "",
                            "-",
                            "—",
                            "/",
                        )
                        and parsed_cell
                        is None
                    ):
                        flags.append(
                            "CORRUPT_NUMERIC_GLYPH"
                        )
                        break

                locator = (
                    _row_locator(
                        row
                    )
                )

                observation = (
                    ReservoirObservation(
                        observation_date=(
                            asset.publication_date
                        ),
                        region=region,
                        reservoir_name_raw=(
                            raw_name
                        ),
                        reservoir_name=(
                            clean_reservoir_name(
                                raw_name
                            )
                        ),
                        normal_level_m=(
                            normal_level
                        ),
                        normal_volume_mln_m3=(
                            normal_volume
                        ),
                        actual_level_m=(
                            actual_level
                        ),
                        actual_volume_mln_m3=(
                            actual_volume
                        ),
                        inflow_m3_s=(
                            inflow
                        ),
                        release_m3_s=(
                            release
                        ),
                        source_language=(
                            language
                        ),
                        source_asset_id=(
                            asset.asset_id
                        ),
                        source_url=(
                            asset.source_url
                        ),
                        source_page_url=(
                            source_page_url
                        ),
                        source_page=(
                            locator.page
                            if locator
                            else None
                        ),
                        source_table_id=(
                            locator.table_id
                            if locator
                            else table.table_id
                        ),
                        source_row=(
                            locator.row
                            if locator
                            else None
                        ),
                        extraction_method=(
                            str(
                                table.metadata.get(
                                    "extraction_method",
                                    "pdf_table",
                                )
                            )
                        ),
                        quality_flags=(
                            sorted(
                                set(flags)
                            )
                        ),
                    )
                )

                signature = tuple(
                    values[:6]
                )

                existing = (
                    reservoir_by_signature
                    .get(signature)
                )

                if (
                    existing is None
                    or (
                        observation.source_page
                        or 0
                    ) > (
                        existing.source_page
                        or 0
                    )
                ):
                    reservoir_by_signature[
                        signature
                    ] = observation

        result.reservoirs = list(
            reservoir_by_signature
            .values()
        )

        if (
            result.hydrology
            and any(
                "CORRUPT_NUMERIC_GLYPH"
                in observation.quality_flags
                for observation
                in result.hydrology
            )
        ):
            result.warnings.append(
                "OCR_RECOMMENDED_FOR_NUMERIC_GLYPHS"
            )

        if (
            result.reservoirs
            and any(
                "CORRUPT_NUMERIC_GLYPH"
                in observation.quality_flags
                for observation
                in result.reservoirs
            )
        ):
            if (
                "OCR_RECOMMENDED_FOR_NUMERIC_GLYPHS"
                not in result.warnings
            ):
                result.warnings.append(
                    "OCR_RECOMMENDED_FOR_NUMERIC_GLYPHS"
                )

        return result
