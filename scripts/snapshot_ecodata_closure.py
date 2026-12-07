"""Read-only source-qualified basin inventory before/after archive acquisition."""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.analytics.service import engine
from sqlalchemy import text

QUERY = """
SELECT f.entity_id, e.canonical_name, p.parameter_name, f.unit, f.domain,
       coalesce(f.canonical_metadata->>'source_name',
                f.canonical_metadata->>'source', 'UNSPECIFIED') AS source_namespace,
       count(*) AS fact_count, count(f.value_numeric) AS numeric_count,
       min(f.observation_date) AS first_date, max(f.observation_date) AS last_date
FROM fact_observation f
JOIN dim_entity e USING(entity_id)
JOIN dim_parameter p USING(parameter_id)
WHERE EXISTS (SELECT 1 FROM bridge_basin_scope_entity b
              WHERE b.entity_id=f.entity_id AND b.scope_id=:scope)
  AND f.domain IN ('hydrology','meteorology','meteorology_climatology')
GROUP BY f.entity_id,e.canonical_name,p.parameter_name,f.unit,f.domain,
         coalesce(f.canonical_metadata->>'source_name',
                  f.canonical_metadata->>'source','UNSPECIFIED')
ORDER BY f.entity_id,p.parameter_name,f.unit,source_namespace
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Immutable receipt already exists')
    db = engine()
    with db.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        conn.execute(text("SET LOCAL statement_timeout='180s'"))
        rows = [dict(row) for row in conn.execute(text(QUERY), {'scope':'balkhash-alakol-kz-v1'}).mappings()]
    db.dispose()
    result = {'queried_at':datetime.now(timezone.utc).isoformat(),
              'scope_id':'balkhash-alakol-kz-v1','read_only':True,
              'query':QUERY,'groups':rows,
              'facts':sum(row['fact_count'] for row in rows),
              'numeric_facts':sum(row['numeric_count'] for row in rows),
              'entities':len({row['entity_id'] for row in rows})}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('groups','query')}))

if __name__ == '__main__':
    main()
