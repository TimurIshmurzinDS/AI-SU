import importlib.util
from pathlib import Path
import sqlite3

spec = importlib.util.spec_from_file_location('hpp_hydrology_review', Path(__file__).resolve().parents[1] / 'AI-For-Energy-parser/src/dwh/hpp_hydrology.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_overlapping_daily_facts_never_produce_a_blended_mean():
    """Execute the production aggregate expression on overlapping source facts."""
    import re
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE daily(observation_date TEXT, value_numeric REAL)')
    for view, alias in [('monthly', 'raw_value_mean'), ('quarterly', 'raw_hydrology_value_mean')]:
        sql = next(s for s in module.SCHEMA_STATEMENTS if f'VIEW vw_hpp_hydrology_{view} AS' in s)
        expression = re.search(r'(CASE WHEN COUNT\(\*\).*?END) AS '+alias, sql, re.S)
        assert expression, 'Mean must be guarded against same-day multiple source facts'
        db.execute('DELETE FROM daily')
        db.executemany('INSERT INTO daily VALUES(?,?)', [('2025-01-01', 10), ('2025-01-02', 20)])
        assert db.execute('SELECT '+expression[1]+' FROM daily').fetchone()[0] == 15
        db.execute("INSERT INTO daily VALUES('2025-01-01',12)")
        assert db.execute('SELECT '+expression[1]+' FROM daily').fetchone()[0] is None
        assert 'OVERLAPPING_SOURCE_FACTS_NOT_AGGREGATED' in sql
    db.close()


def test_postgres_view_overlap_and_zero_semantics():
    """Session-local tables/views: never replaces production analytical views."""
    import pytest
    from sqlalchemy import text
    from backend.analytics.service import engine
    db = engine()
    try:
        connection = db.connect()
    except Exception:
        db.dispose()
        pytest.skip('Configured PostgreSQL unavailable for session-local SQL fixture')
    try:
        with connection.begin():
            connection.execute(text('''CREATE TEMP TABLE vw_hpp_hydrology_daily (
              hpp_entity_id TEXT,hpp_name TEXT,river_entity_id TEXT,river_name TEXT,
              station_entity_id TEXT,station_name TEXT,station_role TEXT,observation_date DATE,
              parameter_id TEXT,parameter_name TEXT,unit TEXT,value_numeric DOUBLE PRECISION)'''))
            connection.execute(text('''CREATE TEMP TABLE fact_hydropower_generation_quarterly (
              station_entity_id TEXT,year INTEGER,quarter INTEGER,generation_unit TEXT,unit_status TEXT,
              generation_value DOUBLE PRECISION,source_name TEXT)'''))
            connection.execute(text('''INSERT INTO vw_hpp_hydrology_daily
              SELECT 'hpp','HPP','river','River','station','Station','UPSTREAM',day,
                     'q','discharge','m3/s',0 FROM generate_series(DATE '2025-01-01',DATE '2025-03-31',INTERVAL '1 day') day'''))
            for name in ('monthly','quarterly'):
                statement = next(s for s in module.SCHEMA_STATEMENTS if f'VIEW vw_hpp_hydrology_{name} AS' in s)
                connection.execute(text(statement.replace('CREATE OR REPLACE VIEW','CREATE OR REPLACE TEMP VIEW')))
            for name, column in [('monthly','validated_value_mean'),('quarterly','validated_hydrology_value_mean')]:
                assert connection.execute(text(f'SELECT {column} FROM vw_hpp_hydrology_{name} LIMIT 1')).scalar() == 0
            connection.execute(text("INSERT INTO vw_hpp_hydrology_daily SELECT hpp_entity_id,hpp_name,river_entity_id,river_name,station_entity_id,station_name,station_role,observation_date,parameter_id,parameter_name,unit,12 FROM vw_hpp_hydrology_daily WHERE observation_date=DATE '2025-01-01'"))
            for name, column in [('monthly','validated_value_mean'),('quarterly','validated_hydrology_value_mean')]:
                row = connection.execute(text(f'SELECT {column},meets_coverage_threshold FROM vw_hpp_hydrology_{name} ORDER BY 1 NULLS FIRST LIMIT 1')).first()
                assert row[0] is None and row[1] is False
    finally:
        connection.close()
        db.dispose()
