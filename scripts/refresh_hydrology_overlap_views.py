"""Refresh only the three source-overlap analytical views; dry-run by default."""
import argparse
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
spec = importlib.util.spec_from_file_location('hpp_overlap_schema', ROOT/'AI-For-Energy-parser/src/dwh/hpp_hydrology.py')
schema = importlib.util.module_from_spec(spec)
spec.loader.exec_module(schema)
VIEWS = ('vw_hpp_hydrology_monthly','vw_hpp_hydrology_quarterly','vw_hpp_hydrology_source_overlap')


def refresh(engine, apply=False):
    from sqlalchemy import text
    statements = [next(s for s in schema.SCHEMA_STATEMENTS if f'VIEW {name} AS' in s) for name in VIEWS]
    if apply:
        with engine.begin() as connection:
            for statement in statements: connection.execute(text(statement))
    return {'applied':apply,'views':list(VIEWS)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args = parser.parse_args()
    from backend.analytics.service import engine
    import json
    db=engine()
    try: print(json.dumps(refresh(db,args.apply)))
    finally: db.dispose()
