from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from src.dwh.db import connect
from src.sources.temporal_window import current_three_calendar_year_window
from src.storage.catalog import AssetCatalog


def _months(start: date, end: date) -> list[str]:
    result = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        result.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return result


def _source_rows(cur) -> list[dict]:
    cur.execute(
        """
        WITH temporal AS (
            SELECT DISTINCT f.canonical_fact_id, s.source_name, f.observation_date
            FROM fact_observation f
            JOIN fact_provenance p USING (canonical_fact_id)
            JOIN dim_source s USING (source_id)
            WHERE f.observation_date IS NOT NULL
        )
        SELECT source_name, MIN(observation_date), MAX(observation_date),
               COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM observation_date) = %s),
               COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM observation_date) = %s),
               COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM observation_date) = %s)
        FROM temporal GROUP BY source_name ORDER BY source_name
        """,
        (date.today().year - 2, date.today().year - 1, date.today().year),
    )
    rows = [
        {
            "source": item[0], "earliest": item[1], "latest": item[2],
            date.today().year - 2: item[3], date.today().year - 1: item[4],
            date.today().year: item[5],
        }
        for item in cur.fetchall()
    ]
    return rows


def generate(path: Path) -> dict:
    start, end = current_three_calendar_year_window()
    with connect() as conn, conn.cursor() as cur:
        rows = _source_rows(cur)
        cur.execute(
            """
            SELECT MIN(observation_date), MAX(observation_date),
                   COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM observation_date) = %s),
                   COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM observation_date) = %s),
                   COUNT(*) FILTER (WHERE EXTRACT(YEAR FROM observation_date) = %s)
            FROM vw_hydropost_observations
            """,
            (end.year - 2, end.year - 1, end.year),
        )
        item = cur.fetchone()
        rows.insert(0, {
            "source": "kazhydromet:ibb_application",
            "earliest": item[0], "latest": item[1],
            end.year - 2: item[2], end.year - 1: item[3], end.year: item[4],
        })

        cur.execute(
            """
            WITH temporal AS (
                SELECT DISTINCT f.canonical_fact_id, s.source_name, f.observation_date
                FROM fact_observation f
                JOIN fact_provenance p USING (canonical_fact_id)
                JOIN dim_source s USING (source_id)
                WHERE f.observation_date BETWEEN %s AND %s
            )
            SELECT source_name, to_char(observation_date, 'YYYY-MM') AS month_label
            FROM temporal GROUP BY source_name, month_label
            """,
            (start, end),
        )
        present = defaultdict(set)
        for source, month in cur.fetchall():
            present[source].add(month)

        cur.execute(
            """
            SELECT to_char(observation_date, 'YYYY-MM')
            FROM vw_hydropost_observations GROUP BY 1
            """
        )
        present["kazhydromet:ibb_application"] = {item[0] for item in cur.fetchall()}

    expected = _months(start, end)
    bronze_products: dict[str, dict[str, object]] = {}
    seen_assets = set()
    for asset in AssetCatalog().find_by_source("kazhydromet"):
        if asset.publication_date is None or not start <= asset.publication_date <= end:
            continue
        discovery = asset.metadata.get("discovery_metadata") or {}
        product = str(
            discovery.get("kazhydromet_product")
            or asset.metadata.get("kazhydromet_product")
            or "legacy_hydrology_daily"
        )
        key = (product, asset.source_url or asset.asset_id)
        if key in seen_assets:
            continue
        seen_assets.add(key)
        item = bronze_products.setdefault(
            product,
            {"assets": 0, "earliest": asset.publication_date, "latest": asset.publication_date},
        )
        item["assets"] = int(item["assets"]) + 1
        item["earliest"] = min(item["earliest"], asset.publication_date)
        item["latest"] = max(item["latest"], asset.publication_date)
    lines = [
        f"# Temporal data coverage — {end.isoformat()}", "",
        f"Ingestion window: `{start.isoformat()}..{end.isoformat()}`. ",
        "Raw/Bronze and general DWH history outside this window were preserved.", "",
        (
            "| Temporal source | Earliest imported | Latest imported | "
            f"{end.year - 2} | {end.year - 1} | {end.year} |"
        ),
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| `{row['source']}` | {row['earliest'] or '—'} | {row['latest'] or '—'} | "
            f"{row.get(end.year - 2, 0)} | {row.get(end.year - 1, 0)} | "
            f"{row.get(end.year, 0)} |"
        )
    lines += [
        "", "## Bronze inventory (unique source URLs)", "",
        "These are imported source documents, not application fact records.", "",
        "| Kazhydromet product | Earliest document | Latest document | Assets |",
        "|---|---:|---:|---:|",
    ]
    for product, item in sorted(bronze_products.items()):
        lines.append(
            f"| `{product}` | {item['earliest']} | {item['latest']} | {item['assets']} |"
        )
    lines += ["", "## Missing months in the requested window", ""]
    for row in rows:
        missing = [month for month in expected if month not in present[row["source"]]]
        missing_years = [
            str(year)
            for year in range(start.year, end.year + 1)
            if all(f"{year:04d}-{month:02d}" in missing for month in range(1, 13)
                   if date(year, month, 1) <= end)
        ]
        lines.append(f"- `{row['source']}`: missing months: {', '.join(missing) or 'none'}; "
                     f"missing years: {', '.join(missing_years) or 'none'}.")
    lines += [
        "", "## Interpretation", "",
        "Counts are distinct DWH fact records, not files. The application row contains only "
        "facts linked to registered Ili–Balkhash hydroposts. A missing month means no imported "
        "fact exists for that month; it is not filled synthetically.", "",
        f"Generated at `{datetime.now(timezone.utc).isoformat()}`.", "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return {"path": str(path), "sources": len(rows), "window": [str(start), str(end)]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=f"../TEMPORAL_DATA_COVERAGE_{date.today()}.md")
    args = parser.parse_args()
    print(generate(Path(args.output)))


if __name__ == "__main__":
    main()
