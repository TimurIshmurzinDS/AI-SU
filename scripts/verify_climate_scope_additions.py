"""SELECT-only full-field readback of a reviewed meteorological additions archive."""
import argparse,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_kazhydromet_climate import (verified_input,observation_payload,
    document_id,entity_id,NAME,SOURCE,URL,digest)
from sqlalchemy import create_engine,MetaData,Table,select,text
from sqlalchemy.engine import make_url
from dotenv import load_dotenv


def exact_fields(actual,expected):
    if actual is None or any(actual.get(k)!=v for k,v in expected.items()):
        raise ValueError('Exact persisted value/provenance mismatch')


def verify(connection,path,scope_manifest):
    manifest,stations,documents,specs,rows=verified_input(path,scope_manifest)
    connection.execute(text('SET TRANSACTION READ ONLY'))
    metadata=MetaData();tables={n:Table(n,metadata,autoload_with=connection) for n in
        ['dim_entity','dim_parameter','dim_document','fact_observation','fact_provenance']}
    for code,feature in stations.items():
        props=feature['properties'];name=props['archive_name']
        expected=dict(entity_id=entity_id(code),entity_type='meteorological_station',canonical_name=name,normalized_name=name.casefold().strip(),
            metadata={'source_namespace':NAME,'provider_station_code':code,'coordinate_source':props['coordinate_source_url'],
                'coordinates':feature['geometry']['coordinates'],'boundary_sha256':manifest['boundary_sha256'],
                'zone_id':props['zone_id'],'identity_basis':props['identity_basis']})
        t=tables['dim_entity'];actual=connection.execute(select(t).where(t.c.entity_id==expected['entity_id'])).mappings().one()
        exact_fields(actual,expected)
    for key,spec in specs.items():
        t=tables['dim_parameter'];actual=connection.execute(select(t).where(t.c.domain=='meteorology',t.c.parameter_name==key)).mappings().one()
        if actual['canonical_unit']!=spec['unit']:raise ValueError('Parameter unit mismatch')
        spec['parameter_id']=actual['parameter_id']
    for code,d in documents.items():
        expected=dict(asset_id=document_id(d['sha256']),source_id=SOURCE,original_filename=Path(d['local_path']).name,
            source_url=URL,detected_format='xlsx',detected_mime_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            sha256=d['sha256'],bronze_path=d['local_path'],metadata={'station_code':code,'requested_inputs':d['requested_inputs']})
        t=tables['dim_document'];actual=connection.execute(select(t).where(t.c.asset_id==expected['asset_id'])).mappings().one()
        exact_fields(actual,expected)
    batch=[];checked=0
    def flush():
        nonlocal checked
        if not batch:return
        ids=[p['canonical_fact_id'] for p,_ in batch]
        t=tables['fact_observation'];facts={r['canonical_fact_id']:r for r in connection.execute(select(t).where(t.c.canonical_fact_id.in_(ids))).mappings()}
        t=tables['fact_provenance'];proofs={(r['canonical_fact_id'],r['asset_id'],r['evidence_id']):r for r in connection.execute(select(t).where(t.c.canonical_fact_id.in_(ids))).mappings()}
        for payload,proof in batch:
            actual=facts.get(payload['canonical_fact_id']);exact_fields(actual,payload)
            if actual.get('value_text') is not None or actual.get('value_json') is not None:raise ValueError('Unexpected typed value')
            exact_fields(proofs.get((proof['canonical_fact_id'],proof['asset_id'],proof['evidence_id'])),proof)
        checked+=len(batch);batch.clear()
    for row in rows():
        code=row['station_id'];d=documents[code];payload=observation_payload(row,specs,manifest['boundary_sha256'])
        proof=dict(canonical_fact_id=payload['canonical_fact_id'],asset_id=document_id(d['sha256']),source_id=SOURCE,
            evidence_id=f"xlsx:{code}:{row['date']}:{row['parameter_id']}",validation_score=None,
            metadata={'source_sha256':d['sha256'],'source_path':d['local_path'],'source_column':specs[row['parameter_id']]['source_column'],'station_code':code,'date':row['date']})
        batch.append((payload,proof))
        if len(batch)>=5000:flush()
    flush()
    if checked!=manifest['numeric_measurements']:raise ValueError('Source row count mismatch')
    return dict(status='EXACT_PERSISTED_VERIFIED',read_only=True,scope_id=manifest['scope_id'],
        facts=checked,provenance=checked,documents=len(documents),source_manifest_sha256=digest(path))


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--scope-manifest',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    load_dotenv(ROOT/'.env',override=False);engine=create_engine(make_url(os.environ['DWH_DATABASE_URL']).set(host='localhost',port=5433))
    with engine.connect() as conn:result=verify(conn,a.manifest,a.scope_manifest)
    engine.dispose();a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(json.dumps(result))


if __name__=='__main__':main()
