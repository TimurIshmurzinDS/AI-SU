"""Add immutable, checksum-backed basin observations. Default: read-only validation."""
from __future__ import annotations
import argparse
import calendar
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import sys
from urllib.parse import urlparse
from sqlalchemy import inspect, text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SOURCE_FIELDS = 'source_id url sha256 local_path retrieved_at publisher document_title metadata_json'.split()
FACT_FIELDS = 'evidence_id entity_id metric value_numeric unit period_start period_end temporal_resolution spatial_scope evidence_basis source_id source_locator metadata_json'.split()
UNITS = {'water_level':'m_Baltic', 'ili_discharge':'m3/s', 'eastern_tributaries_discharge':'m3/s', 'storage_beginning':'km3', 'storage_end':'km3', 'relative_balance_residual':'%'}
for _metric in ['ili_inflow','eastern_tributaries_inflow','precipitation','groundwater_inflow','total_incoming','evaporation','delta_losses','total_outgoing','storage_change','incoming_minus_outgoing','signed_balance_residual']:
    UNITS[_metric] = 'million_m3'
SIGNED = {'storage_change','incoming_minus_outgoing','signed_balance_residual','relative_balance_residual'}


def _serialized(row):
    return {k: json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',',':')) if k == 'metadata_json' else v for k,v in row.items()}


def ingest(payload, engine, *, root=ROOT, apply=False):
    if set(payload) != {'sources','facts'}: raise ValueError('Unexpected manifest fields')
    root = Path(root).resolve()
    sources, facts = payload['sources'], payload['facts']
    if len({s['source_id'] for s in sources}) != len(sources): raise ValueError('Duplicate source IDs')
    if len({f['evidence_id'] for f in facts}) != len(facts): raise ValueError('Duplicate evidence IDs')
    for s in sources:
        if set(s) != set(SOURCE_FIELDS): raise ValueError('Invalid source fields')
        p = (root / s['local_path']).resolve()
        if Path(s['local_path']).is_absolute() or '..' in Path(s['local_path']).parts or not p.is_relative_to(root): raise ValueError('Unsafe archive path')
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != s['sha256']: raise ValueError('Archive checksum mismatch')
        u=urlparse(s['url'])
        if u.scheme != 'https' or not u.netloc or u.username or u.password: raise ValueError('Public HTTPS source required')
        if datetime.fromisoformat(s['retrieved_at']).tzinfo is None: raise ValueError('Retrieval timezone required')
        if not isinstance(s['metadata_json'],dict): raise ValueError('Source metadata must be an object')
    source_ids={s['source_id'] for s in sources}
    for f in facts:
        if set(f) != set(FACT_FIELDS): raise ValueError('Invalid fact fields')
        if f['source_id'] not in source_ids: raise ValueError('Unknown source')
        if f['metric'] not in UNITS or UNITS[f['metric']] != f['unit']: raise ValueError('Invalid metric/unit')
        v=f['value_numeric']
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or (v<0 and f['metric'] not in SIGNED): raise ValueError('Invalid value')
        start,end=date.fromisoformat(f['period_start']),date.fromisoformat(f['period_end'])
        t=f['temporal_resolution']
        if t in {'MONTHLY_MEAN','MONTHLY_TOTAL','MONTHLY_BOUNDARY_STORAGE','MONTHLY_REPORTED_BALANCE'}:
            valid=start.day==1 and end==date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])
        elif t in {'ANNUAL_MEAN','ANNUAL_TOTAL','ANNUAL_BOUNDARY_STORAGE','ANNUAL_REPORTED_BALANCE'}:
            valid=start==date(start.year,1,1) and end==date(start.year,12,31)
        elif t=='POINT_IN_TIME': valid=start==end
        else: valid=False
        if not valid: raise ValueError('Invalid reporting period')
        if not f['source_locator'] or not f['spatial_scope'] or f['evidence_basis'] not in {'OFFICIAL_HYDROLOGICAL_REPORT','OFFICIAL_REPORTED_WATER_BALANCE'} or not isinstance(f['metadata_json'],dict): raise ValueError('Missing evidence context')
    rows=[('basin_water_source', 'source_id', SOURCE_FIELDS, sources),('fact_basin_water_resource','evidence_id',FACT_FIELDS,facts)]
    pending={}
    with engine.begin() as c:
        entities={r[0] for r in c.execute(text('SELECT entity_id FROM dim_entity'))}
        if any(f['entity_id'] not in entities for f in facts): raise ValueError('Unknown canonical entity')
        tables=set(inspect(c).get_table_names())
        for table,key,fields,items in rows:
            pending[table]=[]
            for row in items:
                serialized=_serialized(row)
                old=c.execute(text(f'SELECT * FROM {table} WHERE {key}=:id'),{'id':row[key]}).mappings().first() if table in tables else None
                if old is not None and dict(old) != serialized: raise ValueError(f'Existing {table} record is immutable: {row[key]}')
                if old is None: pending[table].append(serialized)
        if apply:
            for table,key,fields,items in rows:
                columns=', '.join(f'{f} '+('DOUBLE PRECISION' if f=='value_numeric' else 'TEXT')+(' PRIMARY KEY' if f==key else ' NOT NULL') for f in fields)
                c.execute(text(f'CREATE TABLE IF NOT EXISTS {table} ({columns})'))
                if pending[table]:
                    c.execute(text(f"INSERT INTO {table} ({','.join(fields)}) VALUES ({','.join(':'+f for f in fields)})"),pending[table])
            c.execute(text('CREATE INDEX IF NOT EXISTS idx_basin_water_entity_metric ON fact_basin_water_resource(entity_id, metric)'))
    return {'applied':apply,'sources':len(sources),'facts':len(facts),'inserted_facts':len(pending['fact_basin_water_resource']) if apply else 0}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--manifest',type=Path,default=ROOT/'data/assessment_context/ili_balkhash_water_resources.json')
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    from backend.analytics.service import engine
    db=engine()
    try: print(json.dumps(ingest(json.loads(args.manifest.read_text(encoding='utf-8')),db,apply=args.apply)))
    finally: db.dispose()
