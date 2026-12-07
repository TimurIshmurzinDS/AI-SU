"""Add only previously excluded, exact-code official management-basin hydro series."""
import argparse,csv,json,sys
from pathlib import Path
from sqlalchemy import text,MetaData,Table,select
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import ingest_kazhydromet_hydro_archive as base
from backend.analytics.basin_scope import KAZAKHSTAN_SCOPE as SCOPE,load_scope
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/hydro'
HIST=base.DEFAULT.parent/'historical-registry-f2c4bc955bc067be0dd8b71535dd2e15578953a84f4ad37189943c3702bf02d1.jsonl'

def prepare():
    manifest,_,original_rows=base.verified_input(base.DEFAULT,HIST)
    scope=load_scope(SCOPE)
    stations=base.read(base.DEFAULT.parent/'stations.json')
    registry={r['entity_id']:r for r in map(json.loads,(ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl').read_text(encoding='utf8').splitlines())}
    selected={}
    for s in stations:
        if s['scope_status']=='REVIEWED_CONNECTED_DRAINAGE':continue
        if s['source_basin']!='BALHASH-ALAKOL':raise ValueError('Wrong official management basin')
        if not s.get('canonical_entity_id'):
            if any(v['rows'] for v in s['series'].values()):raise ValueError('Observed station lacks exact identity')
            continue
        e=registry[s['canonical_entity_id']]
        if str(e.get('metadata',{}).get('post_code'))!=s['station_code'] or e['entity_type']!='hydrological_station':
            raise ValueError('Current canonical provider-code identity differs')
        selected[s['station_code']]=s
    documents=[d for d in manifest['raw_sources'] if d['station_code'] in selected]
    def rows():
        for r in original_rows():
            if r['station_code'] not in selected:continue
            if r['canonical_entity_id']!=selected[r['station_code']]['canonical_entity_id']:raise ValueError('CSV exact identity differs')
            yield {**r,'scope_status':'REVIEWED_WATER_MANAGEMENT_BASIN'}
    return scope,selected,documents,rows

def verify(c,documents,rows,sha):
    """SELECT-only comparison of every fact field and raw-document provenance."""
    md=MetaData();fact=Table('fact_observation',md,autoload_with=c);prov=Table('fact_provenance',md,autoload_with=c)
    document=Table('dim_document',md,autoload_with=c)
    for d in documents:
        expected={'asset_id':base.document_id(d['sha256']),'source_id':base.SOURCE,'original_filename':Path(d['path']).name,
            'source_url':d['source_url'],'detected_format':'json','detected_mime_type':'application/json','sha256':d['sha256'],
            'bronze_path':d['path'],'metadata':{'station_code':d['station_code'],'protocol':'Shiny WebSocket request and raw response frames','content_addressed':True}}
        actual=c.execute(select(document).where(document.c.asset_id==expected['asset_id'])).mappings().first()
        if actual is None or any(actual[k]!=v for k,v in expected.items()):raise ValueError('Exact hydro document readback mismatch')
    docs={d['station_code']:d for d in documents}
    parameters={r['parameter_name']:r['parameter_id'] for r in c.execute(text("SELECT parameter_id,parameter_name FROM dim_parameter WHERE domain='hydrology'")).mappings()}
    count=0;nulls=0;batch=[]
    def check(batch):
        nonlocal count,nulls
        expected=[base.observation_payload(r,parameters,sha,reviewed_scope=SCOPE) for r in batch]
        ids=[r['canonical_fact_id'] for r in expected]
        actual={r['canonical_fact_id']:r for r in c.execute(select(fact).where(fact.c.canonical_fact_id.in_(ids))).mappings()}
        proofs={(r['canonical_fact_id'],r['asset_id'],r['evidence_id']):r for r in c.execute(select(prov).where(prov.c.canonical_fact_id.in_(ids))).mappings()}
        for raw,e in zip(batch,expected):
            a=actual.get(e['canonical_fact_id'])
            if a is None or any(a[k]!=v for k,v in e.items()) or a['value_text'] is not None or a['value_json'] is not None:raise ValueError('Exact hydro fact readback mismatch')
            d=docs[raw['station_code']]
            key=(e['canonical_fact_id'],base.document_id(d['sha256']),f"shiny:{raw['station_code']}:{raw['parameter']}:{raw['date']}")
            p=proofs.get(key)
            expectedmeta={'source_url':base.URL,'source_sha256':d['sha256'],'raw_response_path':d['path'],
                'locator':{'station_code':raw['station_code'],'table':'table_1' if raw['parameter']=='water_level' else 'table_2','date':raw['date']},
                'validation':'SOURCE_PUBLISHED_NOT_INDEPENDENTLY_VALIDATED'}
            if p is None or p['source_id']!=base.SOURCE or p['metadata']!=expectedmeta:raise ValueError('Exact hydro provenance readback mismatch')
            count+=1;nulls+=e['value_numeric'] is None
    for r in rows:
        batch.append(r)
        if len(batch)>=1000:check(batch);batch=[]
    if batch:check(batch)
    return {'exact_observations':count,'exact_provenance':count,'source_nulls':nulls}

def main():
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--check-db',action='store_true');p.add_argument('--verify-only',action='store_true');a=p.parse_args()
    scope,selected,documents,rows=prepare();expected=sum(v['rows'] for s in selected.values() for v in s['series'].values())
    count=sum(1 for _ in rows())
    if count!=expected or count!=222445:raise ValueError('Reviewed extension row count differs')
    result={'scope_id':SCOPE,'boundary_sha256':scope['boundary']['sha256'],'original_manifest_sha256':base.digest(base.DEFAULT),
        'selected_station_codes':sorted(selected),'expected_additional_observations':count,'original_connected_observations_preserved':982925,
        'membership_basis':'OFFICIAL_PROVIDER_WATER_MANAGEMENT_BASIN_ASSIGNMENT','coordinate_or_reach_connectivity_inferred':False,'status':'OFFLINE_VERIFIED'}
    if a.apply or a.check_db or a.verify_only:
        from backend.analytics.service import engine
        db=engine()
        try:
            with db.connect() as c:
                tx=c.begin()
                if c.dialect.name=='postgresql':
                    c.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'+(' READ ONLY' if a.verify_only else '')))
                membership=set(c.execute(text('SELECT entity_id FROM bridge_basin_scope_entity WHERE scope_id=:scope AND boundary_sha256=:sha'),{'scope':SCOPE,'sha':scope['boundary']['sha256']}).scalars())
                if not {s['canonical_entity_id'] for s in selected.values()}<=membership:raise ValueError('Station membership not persisted for reviewed scope')
                before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                if not a.verify_only:result['ingestion']=base.ingest(c,documents,rows(),scope['boundary']['sha256'],reviewed_scope=SCOPE)
                result['verification']=verify(c,documents,rows(),scope['boundary']['sha256'])
                after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                if after-before!=(result.get('ingestion') or {}).get('inserted_observations',0):raise ValueError('Unexpected observation cardinality change')
                result.update(before_observations=before,after_observations=after)
                if a.apply:tx.commit();result['status']='APPLIED_EXACT_VERIFIED'
                else:tx.rollback();result['status']='READ_ONLY_VERIFIED' if a.verify_only else 'ROLLED_BACK_EXACT_VERIFIED'
        finally:db.dispose()
    OUT.mkdir(parents=True,exist_ok=True)
    name='verification.json' if a.verify_only else 'ingestion.json' if a.apply else 'dry-run.json'
    target=OUT/name
    if target.exists() and a.apply:target=OUT/'replay.json'
    target.write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))
if __name__=='__main__':main()
