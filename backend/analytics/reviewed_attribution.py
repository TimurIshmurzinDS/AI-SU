"""Additive, exact-fingerprint correction of the four reviewed Baskan rows."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from sqlalchemy import text

ROOT=Path(__file__).resolve().parents[2]
OLD_ONE='ent_a136a31df21e54d1a19bbda5154db4cf'
OLD_TWO='ent_d60d38b9c1105adeac3dee3e08c949a1'


def _meta(value):
    return json.loads(value) if isinstance(value,str) else value


def verify_fingerprint(row,proposal):
    for key in ('station_entity_id','year','source_name','source_asset_id','source_table_id','source_row','generation_value','generation_unit'):
        if row.get(key)!=proposal.get(key):
            raise ValueError(f'Annual attribution fingerprint changed: {key}')
    if (_meta(row.get('metadata')) or {}).get('raw_name')!=proposal['raw_name']:
        raise ValueError('Annual attribution raw source name changed')


def apply_reviewed_corrections(engine):
    """Apply to the PostgreSQL DWH only; read adapters remain SQLite-testable."""
    if engine.dialect.name != 'postgresql':
        raise ValueError('Reviewed attribution application requires PostgreSQL')
    publication=json.loads((ROOT/'data/assessment_context/quarterly-unit-evidence.json').read_text(encoding='utf-8'))
    reviewed=publication['annual_attribution_conflicts']
    specs={(OLD_ONE,2024):(16.26,45,OLD_TWO),(OLD_ONE,2025):(13.209,45,OLD_TWO),
           (OLD_TWO,2024):(2.581,46,OLD_ONE),(OLD_TWO,2025):(20.698,46,OLD_ONE)}
    proposals=[]
    for review in reviewed:
        parts=review['evidence_id'].split(':')
        identity,year,source=parts[1],int(parts[2]),parts[3]
        if (identity,year) not in specs: continue
        value,row,target=specs[(identity,year)]
        if review['expected_value']!=value or review['source_row']!=row or review['proposed_entity_id']!=target:
            raise ValueError('Curated Baskan review differs from reviewed specification')
        proposals.append({'station_entity_id':identity,'target_entity_id':target,'year':year,
            'source_name':source,'source_asset_id':review['source_asset_id'],
            'source_table_id':review['source_table_id'],'source_row':row,
            'generation_value':value,'generation_unit':'million_kWh','raw_name':review['source_raw_name']})
    if len(proposals)!=4: raise ValueError('Exactly four reviewed Baskan annual rows are required')
    with engine.begin() as c:
        proof_rows=[dict(r) for r in c.execute(text('''SELECT f.entity_id,f.value_numeric,f.unit,f.source_locator,
            s.source_id,s.url,s.sha256 FROM fact_pilot_evidence f JOIN pilot_evidence_source s ON s.source_id=f.source_id
            WHERE f.metric='installed_capacity_mw' AND f.entity_id IN (:one,:two)'''),{'one':OLD_ONE,'two':OLD_TWO}).mappings()]
        one=next((r for r in proof_rows if r['entity_id']==OLD_TWO and r['value_numeric']==4.2
                  and r['url']=='https://energomost.kz/upperbaskan1/' and r['unit']=='MW'),None)
        two=next((r for r in proof_rows if r['entity_id']==OLD_ONE and r['value_numeric']==14.9
                  and r['url'].startswith('https://ecoastana.kz/') and r['unit']=='MW'),None)
        if not one or not two or not all(r['sha256'] and r['source_locator'] for r in (one,two)):
            raise ValueError('Independent operator/validator identity proof is missing')
        for proposal in proposals:
            existing=c.execute(text('''SELECT * FROM fact_hydropower_generation_annual
                WHERE station_entity_id=:station_entity_id AND year=:year AND source_name=:source_name'''),proposal).mappings().first()
            if existing is None: raise ValueError('Original annual row missing')
            verify_fingerprint(dict(existing),proposal)
        c.execute(text('''CREATE TABLE IF NOT EXISTS reviewed_generation_attribution (
            correction_id TEXT PRIMARY KEY,source_entity_id TEXT NOT NULL,target_entity_id TEXT NOT NULL,
            year INTEGER NOT NULL,source_name TEXT NOT NULL,source_asset_id TEXT NOT NULL,
            source_table_id TEXT NOT NULL,source_row INTEGER NOT NULL,expected_value DOUBLE PRECISION NOT NULL,
            raw_name TEXT NOT NULL,evidence_json TEXT NOT NULL,reviewed_at TEXT NOT NULL,
            UNIQUE(source_entity_id,year,source_name))'''))
        # Upgrade the initial reviewed snapshot only after all four live raw
        # fingerprints above have passed, including the explicit source unit.
        c.execute(text("ALTER TABLE reviewed_generation_attribution ADD COLUMN IF NOT EXISTS expected_unit TEXT NOT NULL DEFAULT 'million_kWh'"))
        for proposal in proposals:
            correction_id='baskan-attribution-'+hashlib.sha256(f"{proposal['station_entity_id']}|{proposal['year']}|{proposal['source_name']}".encode()).hexdigest()[:20]
            evidence={'rule_version':'baskan-annual-attribution-v1','source_proof':[one,two],
                'original_registry_sha256':'4ca29d8669b5997bd4165dbd3c1a18bf1ca1c0aa9cb58bd5e1e85765e7f4c95b',
                'registry_row_for_target':16 if proposal['target_entity_id']==OLD_TWO else 152,
                'basis':'KEGOC explicit HPP1 versus HPP2+3 source names, independent owner/validator capacity and original registry row; not numeric similarity.',
                'original_preserved':True,'causal_inference_allowed':False}
            values={**proposal,'correction_id':correction_id,'evidence_json':json.dumps(evidence,ensure_ascii=False),
                'reviewed_at':datetime.now(timezone.utc).isoformat()}
            old=c.execute(text('SELECT * FROM reviewed_generation_attribution WHERE correction_id=:correction_id'),values).mappings().first()
            if old:
                checked={'source_entity_id':'station_entity_id','target_entity_id':'target_entity_id',
                    'expected_value':'generation_value','expected_unit':'generation_unit','year':'year',
                    'source_name':'source_name','source_asset_id':'source_asset_id',
                    'source_table_id':'source_table_id','source_row':'source_row','raw_name':'raw_name'}
                if any(old[k]!=proposal[v] for k,v in checked.items()):
                    raise ValueError('Existing reviewed correction conflicts; refusing overwrite')
                continue
            c.execute(text('''INSERT INTO reviewed_generation_attribution
                (correction_id,source_entity_id,target_entity_id,year,source_name,source_asset_id,source_table_id,
                 source_row,expected_value,expected_unit,raw_name,evidence_json,reviewed_at)
                VALUES (:correction_id,:station_entity_id,:target_entity_id,:year,:source_name,:source_asset_id,
                        :source_table_id,:source_row,:generation_value,:generation_unit,:raw_name,:evidence_json,:reviewed_at)'''),values)
        raw_name_sql="a.metadata->>'raw_name'"
        c.execute(text(f'''CREATE OR REPLACE VIEW vw_reviewed_hydropower_generation_annual AS
            SELECT COALESCE(r.target_entity_id,a.station_entity_id) AS station_entity_id,
                   a.station_entity_id AS original_entity_id,a.year,a.generation_value,a.generation_unit,
                   a.source_name,a.source_asset_id,a.source_table_id,a.source_row,a.metadata,
                   r.correction_id,r.evidence_json AS attribution_evidence
            FROM fact_hydropower_generation_annual a LEFT JOIN reviewed_generation_attribution r
            ON r.source_entity_id=a.station_entity_id AND r.year=a.year AND r.source_name=a.source_name
            AND r.source_asset_id=a.source_asset_id AND r.source_table_id=a.source_table_id
            AND r.source_row=a.source_row AND r.expected_value=a.generation_value
            AND r.expected_unit=a.generation_unit AND r.raw_name={raw_name_sql}'''))
    return {'corrections':len(proposals),'raw_rows_updated':0,'view':'vw_reviewed_hydropower_generation_annual'}
