"""Immutable source references only: OSM tags never assert canonical identity or flow."""
import argparse,json,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import MetaData,Table,select,text
from shapely.geometry import shape
from shapely.ops import unary_union
from scripts.ingest_balkhash_alakol_scope import ROOT,SCOPE,load_scope,checked_artifact,read,digest,proof,immutable_rows,canonical_sha

FOLDER=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/osm'
SOURCE='OpenStreetMap water-energy context'

def source_row(feature,raw,basin,boundary_sha,raw_sha,provenance):
    p=feature['properties'];identifier=feature['id']
    if identifier!=f"{raw['type']}/{raw['id']}" or p['osm_ref']!=identifier:raise ValueError('OSM identity differs')
    if raw['type'] not in {'node','way','relation'} or p['source_url']!='https://www.openstreetmap.org/'+identifier:raise ValueError('OSM source URL differs')
    if p.get('tags')!=raw.get('tags',{}) or p.get('osm_version')!=raw.get('version') or p.get('osm_timestamp')!=raw.get('timestamp'):raise ValueError('OSM source version/tags differ')
    g=shape(feature['geometry'])
    if g.is_empty or not g.is_valid or not basin.buffer(1e-9).covers(g):raise ValueError('Invalid or outside scoped geometry')
    return {'scope_id':SCOPE,'reference_feature_id':'OSM:'+identifier,'source_name':SOURCE,'source_feature_id':identifier,
        'feature_type':'osm_water_energy_context','geometry':feature['geometry'],
        'properties':{**p,'provenance':provenance,'canonical_identity_confirmed':False,'confirmed_hydrological_connection':False,
          'duplicates_caveat':'Way and relation can represent the same real-world object; no canonical merge or object census.'},
        'source_asset_id':'source:'+raw_sha,'source_sha256':raw_sha,'boundary_sha256':boundary_sha,
        'membership_method':'SOURCE_GEOMETRY_INTERSECTION_AND_CLIP_NOT_FLOW_CONNECTION'}

def prepare():
    scope=load_scope(SCOPE);manifest=read(FOLDER/'manifest.json')
    rawpath=FOLDER/'overpass-response.json';geopath=FOLDER/'basin-osm-context.geojson'
    if manifest['scope_id']!=SCOPE or manifest['boundary_sha256']!=scope['boundary']['sha256'] or manifest['zones_sha256']!=scope['zones']['sha256']:raise ValueError('Scope proof differs')
    for path,key in [(rawpath,'raw_sha256'),(geopath,'geojson_sha256'),(FOLDER/'query.overpassql','query_sha256')]:
        if digest(path)!=manifest[key]:raise ValueError('OSM artifact changed')
    if not manifest['water_energy_only'] or not manifest['complete_query_response']:raise ValueError('Incomplete or wrong thematic source')
    raw=read(rawpath);byid={f"{r['type']}/{r['id']}":r for r in raw['elements']}
    if len(byid)!=len(raw['elements']):raise ValueError('Duplicate source element IDs')
    basin=unary_union([shape(f['geometry']) for f in checked_artifact(scope['boundary'])['features']])
    provenance={k:manifest[k] for k in ('endpoint','query_sha256','raw_sha256','osm_base_timestamp','retrieved_at_utc','license','license_url','attribution','limitations')}
    provenance['artifacts']=[proof(p) for p in (FOLDER/'manifest.json',rawpath,geopath,FOLDER/'query.overpassql')]
    rows=[source_row(f,byid[f['id']],basin,scope['boundary']['sha256'],manifest['raw_sha256'],provenance) for f in read(geopath)['features']]
    from scripts.build_basin_osm_context import element_geometry
    for row in rows:
        expected=element_geometry(byid[row['source_feature_id']]).intersection(basin)
        if not shape(row['geometry']).equals(expected):raise ValueError('Clipped geometry differs from original OSM source')
    if len(rows)!=manifest['basin_features'] or len({r['reference_feature_id'] for r in rows})!=len(rows):raise ValueError('Reference set differs')
    return {'scope_id':SCOPE,'source_name':SOURCE,'references':rows,'input_proofs':provenance['artifacts']+[proof(ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')]}

def verify(c,table,payload):
    actual={r['reference_feature_id']:dict(r) for r in c.execute(select(table).where(table.c.scope_id==SCOPE,table.c.source_name==SOURCE)).mappings()}
    expected={r['reference_feature_id']:r for r in payload['references']}
    if actual!=expected:raise ValueError('Exact OSM reference readback mismatch')
    return len(actual)

def run(apply=False,verify_only=False):
    from backend.analytics.service import engine
    payload=prepare();out=FOLDER/'dwh';out.mkdir(exist_ok=True)
    def save(name,data):
        p=out/name;blob=json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2).encode('utf8')
        if p.exists() and p.read_bytes()!=blob:raise ValueError('Existing receipt differs; choose new version')
        if not p.exists():p.write_bytes(blob)
    save('payload.json',payload)
    result={'status':'PREPARED','references':len(payload['references']),'payload_sha256':digest(out/'payload.json'),'canonical_entities_added':0,'flow_edges_added':0}
    if apply or verify_only:
        db=engine()
        with db.begin() as c:
            table=Table('reviewed_basin_reference_feature',MetaData(),autoload_with=c)
            before=c.scalar(text('SELECT count(*) FROM fact_observation'))
            other_before=[dict(r) for r in c.execute(select(table).where(table.c.source_name!=SOURCE)).mappings()]
            if apply:
                result['inserted']=immutable_rows(c,table,payload['references'],SCOPE,['reference_feature_id'],allow_additional_existing=True)
                result['replay_inserted']=immutable_rows(c,table,payload['references'],SCOPE,['reference_feature_id'],allow_additional_existing=True)
            result['verified_references']=verify(c,table,payload)
            if before!=c.scalar(text('SELECT count(*) FROM fact_observation')):raise ValueError('Fact count changed')
            other_after=[dict(r) for r in c.execute(select(table).where(table.c.source_name!=SOURCE)).mappings()]
            if canonical_sha(sorted(other_before,key=lambda r:(r['scope_id'],r['reference_feature_id'])))!=canonical_sha(sorted(other_after,key=lambda r:(r['scope_id'],r['reference_feature_id']))):raise ValueError('Existing references changed')
            result['facts_unchanged']=before;result['other_reference_rows_unchanged']=len(other_before)
        with db.connect() as c:
            c.execute(text('SET TRANSACTION READ ONLY'))
            result['persisted_verified_references']=verify(c,Table('reviewed_basin_reference_feature',MetaData(),autoload_with=c),payload)
        db.dispose();result['status']='APPLIED_VERIFIED' if apply else 'PERSISTED_VERIFIED'
    name='ingestion.json' if apply else 'verification.json' if verify_only else 'dry-run.json'
    if apply or verify_only:
        attempts=out/'attempts';attempts.mkdir(exist_ok=True)
        save('attempts/'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex+'.json',result)
        if not (out/name).exists():save(name,result)
    else:save(name,result)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group();g.add_argument('--apply',action='store_true');g.add_argument('--verify-only',action='store_true')
    print(json.dumps(run(**vars(p.parse_args()))))
