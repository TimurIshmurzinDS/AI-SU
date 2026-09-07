from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from psycopg import sql

from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.graph.service import GraphService
from src.storage.catalog import AssetCatalog


def jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            result.append(json.loads(line))
    return result


def dwh_counts() -> dict:
    config = DWHConfig.from_env()
    with connect(config) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = 'public'
            ORDER BY table_name
            """
        )
        objects = cur.fetchall()
        counts = {}
        for name, kind in objects:
            cur.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(name)))
            counts[name] = {"kind": kind, "rows": cur.fetchone()[0]}
    return {"database": config.database_url.rsplit("@", 1)[-1], "objects": counts}


def _missing_periods(present: set[str], years: tuple[int, int, int]) -> dict:
    expected = {
        f"{candidate_year}-{month:02d}"
        for candidate_year in years
        for month in range(1, 13)
    }
    return {
        "missing_months_rolling_window": sorted(expected - present),
        "missing_years_rolling_window": [
            candidate_year
            for candidate_year in years
            if not any(value.startswith(f"{candidate_year}-") for value in present)
        ],
    }


def archive_asset_counts(years: tuple[int, int, int]) -> dict:
    """Report dated archive retrievals without treating retained Raw as app data."""
    grouped: dict[str, list] = {}
    for asset in AssetCatalog().iter_assets():
        if asset.publication_date is None:
            continue
        discovery = asset.metadata.get("discovery_metadata") or {}
        product = discovery.get("kazhydromet_product")
        if not product:
            continue
        grouped.setdefault(f"kazhydromet-archive:{product}", []).append(asset)

    result = {}
    for source, assets in sorted(grouped.items()):
        # The catalog can contain repeat retrievals of the same URL. Count the
        # dated source records once while leaving every immutable Raw manifest.
        unique = {}
        for asset in assets:
            key = asset.source_url or asset.sha256 or asset.asset_id
            unique[key] = asset
        dates = sorted(asset.publication_date for asset in unique.values())
        in_window = [value for value in dates if years[0] <= value.year <= years[2]]
        present = {value.strftime("%Y-%m") for value in in_window}
        item = {
            "representation": "raw_archive_assets",
            "earliest_imported_date": dates[0].isoformat(),
            "latest_imported_date": dates[-1].isoformat(),
            "counts_by_year": {
                str(candidate_year): sum(value.year == candidate_year for value in dates)
                for candidate_year in years
            },
            "retained_records_before_window": sum(value.year < years[0] for value in dates),
        }
        if source.endswith("quarterly"):
            item["cadence"] = "quarterly"
            present_quarters = {
                f"{value.year}-Q{((value.month - 1) // 3) + 1}"
                for value in in_window
            }
            expected_quarters = {
                f"{candidate_year}-Q{quarter}"
                for candidate_year in years
                for quarter in range(1, 5)
            }
            item["missing_quarters_rolling_window"] = sorted(
                expected_quarters - present_quarters
            )
            item["missing_years_rolling_window"] = [
                candidate_year for candidate_year in years
                if not any(value.startswith(f"{candidate_year}-") for value in present_quarters)
            ]
        else:
            item.update(_missing_periods(present, years))
        result[source] = item
    return result


def temporal_counts() -> dict:
    config = DWHConfig.from_env()
    year = datetime.now().year
    years = (year - 2, year - 1, year)
    with connect(config) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT COALESCE(s.source_name, 'unknown') AS source_name,
                   MIN(f.observation_date), MAX(f.observation_date),
                   COUNT(DISTINCT f.canonical_fact_id) FILTER (WHERE EXTRACT(YEAR FROM f.observation_date) = %s),
                   COUNT(DISTINCT f.canonical_fact_id) FILTER (WHERE EXTRACT(YEAR FROM f.observation_date) = %s),
                   COUNT(DISTINCT f.canonical_fact_id) FILTER (WHERE EXTRACT(YEAR FROM f.observation_date) = %s),
                   ARRAY_AGG(DISTINCT TO_CHAR(f.observation_date, 'YYYY-MM'))
                       FILTER (WHERE f.observation_date BETWEEN %s::date AND %s::date)
            FROM fact_observation f
            LEFT JOIN fact_provenance p ON p.canonical_fact_id = f.canonical_fact_id
            LEFT JOIN dim_source s ON s.source_id = p.source_id
            WHERE f.observation_date IS NOT NULL
            GROUP BY COALESCE(s.source_name, 'unknown')
            ORDER BY source_name
            """,
            (*years, f"{years[0]}-01-01", f"{years[2]}-12-31"),
        )
        rows = cur.fetchall()
    result = {}
    for source, earliest, latest, count_1, count_2, count_3, months in rows:
        present = set(months or [])
        result[source] = {
            "representation": "dwh_observation_facts",
            "earliest_imported_date": earliest.isoformat() if earliest else None,
            "latest_imported_date": latest.isoformat() if latest else None,
            "counts_by_year": {str(years[0]): count_1, str(years[1]): count_2, str(years[2]): count_3},
            **_missing_periods(present, years),
        }

    with connect(config) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT source_name,
                   MIN(make_date(year, (quarter - 1) * 3 + 1, 1)),
                   MAX((make_date(year, (quarter - 1) * 3 + 1, 1)
                        + INTERVAL '3 months - 1 day')::date),
                   COUNT(*) FILTER (WHERE year = %s),
                   COUNT(*) FILTER (WHERE year = %s),
                   COUNT(*) FILTER (WHERE year = %s),
                   ARRAY_AGG(DISTINCT year::text || '-Q' || quarter::text)
                       FILTER (WHERE year BETWEEN %s AND %s)
            FROM fact_hydropower_generation_quarterly
            GROUP BY source_name
            ORDER BY source_name
            """,
            (*years, years[0], years[2]),
        )
        for source, first_date, last_date, c1, c2, c3, periods in cur.fetchall():
            present_quarters = set(periods or [])
            expected_quarters = {
                f"{candidate_year}-Q{quarter}"
                for candidate_year in years
                for quarter in range(1, 5)
            }
            result[f"{source}:generation"] = {
                "representation": "dwh_quarterly_generation",
                "cadence": "quarterly",
                "earliest_imported_date": first_date.isoformat() if first_date else None,
                "latest_imported_date": last_date.isoformat() if last_date else None,
                "counts_by_year": {str(years[0]): c1, str(years[1]): c2, str(years[2]): c3},
                "missing_quarters_rolling_window": sorted(expected_quarters - present_quarters),
                "missing_years_rolling_window": [
                    candidate_year for candidate_year in years
                    if not any(value.startswith(f"{candidate_year}-") for value in present_quarters)
                ],
            }

    result.update(archive_asset_counts(years))
    return {"window": [f"{years[0]}-01-01", f"{years[2]}-12-31"], "sources": result}


def local_counts(repo: Path) -> dict:
    entities = jsonl(repo / "storage/canonical/entities.jsonl")
    facts = jsonl(repo / "storage/canonical/facts.jsonl")
    relations = jsonl(repo / "storage/canonical/semantic/relations.jsonl")
    assertions = jsonl(repo / "storage/canonical/semantic/assertions.jsonl")
    object_paths = [path for path in (repo / "storage/bronze/objects").rglob("original.*") if path.is_file()]
    manifests = list((repo / "storage/bronze/manifests").rglob("*.json"))
    return {
        "bronze": {"objects": len(object_paths), "bytes": sum(path.stat().st_size for path in object_paths), "manifests": len(manifests)},
        "canonical": {
            "entities": len(entities),
            "facts": len(facts),
            "relations": len(relations),
            "assertions": len(assertions),
            "entity_types": dict(sorted(Counter(item.get("entity_type", "UNKNOWN") for item in entities).items())),
            "predicates": dict(sorted(Counter(item.get("predicate", "UNKNOWN") for item in relations).items())),
        },
    }


def gis_counts(repo: Path) -> dict:
    root = repo.parent / "qgis/data/generated"
    result = {}
    for path in sorted(root.glob("*.geojson")) if root.exists() else []:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            features = payload.get("features", [])
            result[path.stem] = {
                "features": len(features),
                "with_geometry": sum(bool(item.get("geometry")) for item in features),
            }
        except (OSError, json.JSONDecodeError) as exc:
            result[path.stem] = {"error": str(exc)}
    return result


def graph_counts() -> dict:
    service = GraphService()
    result = service.doctor()
    if result.get("ready"):
        try:
            result["semantic"] = service.stats()
        except Exception as exc:
            result["semantic_error"] = f"{type(exc).__name__}: {exc}"
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("label", choices=("before", "after"))
    parser.add_argument("repo", nargs="?", default=".")
    args = parser.parse_args()
    repo = Path(args.repo).resolve()
    report = {
        "label": args.label,
        "generated_at": datetime.now().astimezone().isoformat(),
        "repo": str(repo),
        **local_counts(repo),
        "dwh": dwh_counts(),
        "temporal": temporal_counts(),
        "graphdb": graph_counts(),
        "gis": gis_counts(repo),
    }
    root = repo / "storage/orchestration/platform_audit"
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = root / f"{args.label}_{stamp}.json"
    content = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    path.write_text(content, encoding="utf-8")
    (root / f"latest_{args.label}.json").write_text(content, encoding="utf-8")
    print(path)
    print(json.dumps({"bronze": report["bronze"], "canonical": report["canonical"], "graphdb": report["graphdb"], "gis": report["gis"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
