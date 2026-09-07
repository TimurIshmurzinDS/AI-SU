from __future__ import annotations

import json
from src.dwh.config import DWHConfig
from src.dwh.db import connect
from src.dwh.hydro_registry import ensure_schema

SOURCE_NAME = "kz-renewable-registry-hydro"


def main() -> None:
    config = DWHConfig.from_env()
    ensure_schema(config)
    report = {}
    with connect(config) as conn:
        with conn.cursor() as cur:
            checks = {
                "workforce_rows": "SELECT COUNT(*) FROM fact_hydropower_workforce WHERE source_name=%s",
                "plants_with_total_jobs": "SELECT COUNT(*) FROM fact_hydropower_workforce WHERE source_name=%s AND total_jobs IS NOT NULL",
                "total_jobs_derived": "SELECT COALESCE(SUM(total_jobs),0) FROM fact_hydropower_workforce WHERE source_name=%s",
                "female_jobs_known": "SELECT COALESCE(SUM(female_jobs),0) FROM fact_hydropower_workforce WHERE source_name=%s",
                "male_jobs_known": "SELECT COALESCE(SUM(male_jobs),0) FROM fact_hydropower_workforce WHERE source_name=%s",
                "workforce_warning_rows": "SELECT COUNT(*) FROM fact_hydropower_workforce WHERE source_name=%s AND jsonb_array_length(quality_flags)>0",
                "tariff_rows": "SELECT COUNT(*) FROM fact_hydropower_tariff WHERE source_name=%s",
            }
            for key, sql in checks.items():
                cur.execute(sql, (SOURCE_NAME,))
                report[key] = int(cur.fetchone()[0])
            cur.execute(
                """
                SELECT e.canonical_name, w.female_jobs, w.male_jobs, w.total_jobs,
                       w.total_jobs_derivation, w.quality_flags::text, w.source_row
                FROM fact_hydropower_workforce w
                JOIN dim_entity e ON e.entity_id=w.station_entity_id
                WHERE w.source_name=%s
                ORDER BY w.source_row
                """,
                (SOURCE_NAME,),
            )
            detail = cur.fetchall()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print("\n=== WORKFORCE ROWS ===")
    for row in detail:
        print(f"row={row[6]} | {row[0]} | female={row[1]} | male={row[2]} | total={row[3]} | derivation={row[4]} | flags={row[5]}")


if __name__ == "__main__":
    main()
