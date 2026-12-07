"""Read-only persisted counts against every station/parameter source count."""
import json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_kazhydromet_climate import NAME,SOURCE,entity_id,document_id,read,digest,DEFAULT
from scripts.ingest_kazhydromet_climate_normals import NAME as NORMALS_NAME,source_id
from sqlalchemy import create_engine,text,bindparam
from sqlalchemy.engine import make_url
from dotenv import load_dotenv
def main():
    manifest=read(DEFAULT);load_dotenv(ROOT/'.env',override=False)
    engine=create_engine(make_url(os.environ['DWH_DATABASE_URL']).set(host='localhost',port=5433))
    historical_docs=[document_id(s['sha256']) for s in manifest['sources']]
    with engine.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        actual=conn.execute(text("SELECT f.entity_id,p.parameter_name,f.unit,count(*) AS n,min(f.observation_date) AS first_day,max(f.observation_date) AS last_day FROM fact_observation f JOIN dim_parameter p ON p.parameter_id=f.parameter_id WHERE f.domain='meteorology' AND f.canonical_metadata->>'source_name'=:source AND EXISTS (SELECT 1 FROM fact_provenance fp WHERE fp.canonical_fact_id=f.canonical_fact_id AND fp.asset_id IN :docs) GROUP BY f.entity_id,p.parameter_name,f.unit").bindparams(bindparam('docs',expanding=True)),{'source':NAME,'docs':historical_docs}).mappings().all()
        proofs=conn.scalar(text('SELECT count(*) FROM fact_provenance WHERE source_id=:source AND asset_id IN :docs').bindparams(bindparam('docs',expanding=True)),{'source':SOURCE,'docs':historical_docs})
        entities=conn.scalar(text("SELECT count(*) FROM dim_entity WHERE entity_type='meteorological_station' AND metadata->>'source_namespace'=:source AND entity_id IN :ids").bindparams(bindparam('ids',expanding=True)),{'source':NAME,'ids':[entity_id(s['station_id']) for s in manifest['sources']]})
        docs=conn.scalar(text('SELECT count(*) FROM dim_document WHERE source_id=:source AND asset_id IN :docs').bindparams(bindparam('docs',expanding=True)),{'source':SOURCE,'docs':historical_docs})
        global_docs=conn.scalar(text('SELECT count(*) FROM dim_document WHERE source_id=:source'),{'source':SOURCE})
        global_proofs=conn.scalar(text('SELECT count(*) FROM fact_provenance WHERE source_id=:source'),{'source':SOURCE})
        normals=conn.execute(text("SELECT p.parameter_name,count(*) AS n,count(DISTINCT f.entity_id) AS stations,count(f.observation_date) AS dated_rows FROM fact_observation f JOIN dim_parameter p ON p.parameter_id=f.parameter_id WHERE f.domain='meteorology_climatology' AND f.canonical_metadata->>'source'=:source GROUP BY p.parameter_name"),{'source':NORMALS_NAME}).mappings().all()
        normal_proofs=conn.scalar(text('SELECT count(*) FROM fact_provenance WHERE source_id=:source'),{'source':source_id(NORMALS_NAME)})
    expected={(entity_id(s['station_id']),p):n for s in manifest['station_coverage'] for p,n in s['valid_measurement_counts'].items()}
    result={(r['entity_id'],r['parameter_name']):r['n'] for r in actual}
    units={r['parameter_id']:r['unit'] for r in read(DEFAULT.parent/'parameters.json')}
    if result!=expected or any(r['unit']!=units[r['parameter_name']] for r in actual):raise ValueError('Persisted station/parameter/unit mismatch')
    if proofs!=manifest['numeric_measurements'] or entities!=38 or docs!=38:raise ValueError('Persisted provenance/entity/document mismatch')
    normal_expected=read(DEFAULT.parent/'normals-coverage.json')
    if {r['parameter_name']:{'station_count':r['stations'],'numeric_statistics':r['n']} for r in normals}!=normal_expected or any(r['dated_rows'] for r in normals) or normal_proofs!=1049:raise ValueError('Persisted normals mismatch')
    (DEFAULT.parent/'normals-dwh-persisted-verification.json').write_text(json.dumps(dict(verified=True,statistics=sum(r['n'] for r in normals),provenance_rows=normal_proofs,dated_rows=0,groups=[dict(r) for r in normals],manifest_sha256=digest(DEFAULT.parent/'normals-manifest.json')),indent=2),encoding='utf8')
    output=dict(verified=True,verification_scope='EXACT_HISTORICAL_DOCUMENT_SNAPSHOT',global_documents=global_docs,global_provenance_rows=global_proofs,source_manifest_sha256=digest(DEFAULT),observations=sum(result.values()),provenance_rows=proofs,entities=entities,documents=docs,station_parameter_groups=len(actual),actual_start=str(min(r['first_day'] for r in actual)),actual_end=str(max(r['last_day'] for r in actual)),groups=[dict(r) for r in actual])
    (DEFAULT.parent/'dwh-persisted-verification.json').write_text(json.dumps(output,indent=2,default=str),encoding='utf8');engine.dispose()
    print(json.dumps({k:v for k,v in output.items() if k!='groups'}))
if __name__=='__main__':main()
