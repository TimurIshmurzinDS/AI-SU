"""Add reviewed transboundary membership without changing legacy scope or facts."""
import argparse,hashlib,json,sys
from pathlib import Path
from sqlalchemy import Column,ForeignKey,MetaData,Table,Text,JSON,select,text,inspect
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
SCOPE='ili-balkhash-connected-v1'
OUT=ROOT/'output/basin-coverage/continuation-20261118/connected-membership'

def read(p):return json.loads(p.read_text(encoding='utf8'))
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def proof(p):return {'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)}

def ingest_memberships(engine,scope,boundary,members,*,apply=False):
    if len({m['entity_id'] for m in members})!=len(members):raise ValueError('Duplicate membership')
    if len(boundary)!=64:raise ValueError('Expected SHA256')
    with engine.begin() as c:
        md=MetaData();entities=Table('dim_entity',md,autoload_with=c)
        known=set(c.execute(select(entities.c.entity_id)).scalars())
        if any(m['entity_id'] not in known for m in members):raise ValueError('Reviewed entity absent from DWH')
        bridge=Table('bridge_basin_scope_entity',md,
            Column('scope_id',Text,primary_key=True),Column('entity_id',Text,ForeignKey('dim_entity.entity_id'),primary_key=True),
            Column('boundary_sha256',Text,nullable=False),Column('membership_basis',Text,nullable=False),
            Column('evidence',JSON,nullable=False),Column('metadata',JSON,nullable=False))
        exists=inspect(c).has_table(bridge.name)
        existing={r['entity_id']:dict(r) for r in c.execute(select(bridge).where(bridge.c.scope_id==scope)).mappings()} if exists else {}
        pending=[]
        for m in members:
            row={**m,'scope_id':scope,'boundary_sha256':boundary}
            if m['entity_id'] in existing:
                if existing[m['entity_id']]!=row:raise ValueError('Existing reviewed membership is immutable')
            else:pending.append(row)
        if set(existing)-{m['entity_id'] for m in members}:raise ValueError('Existing scope has unreviewed extra members')
        if apply:
            bridge.create(c,checkfirst=True)
            if pending:c.execute(bridge.insert(),pending)
            prefix='CREATE OR REPLACE VIEW' if c.dialect.name=='postgresql' else 'CREATE VIEW IF NOT EXISTS'
            for view,table,alias in [('vw_connected_basin_entities','dim_entity','e'),('vw_connected_basin_observations','fact_observation','o')]:
                c.execute(text(f"{prefix} {view} AS SELECT {alias}.* FROM {table} {alias} WHERE EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.entity_id={alias}.entity_id AND b.scope_id='{SCOPE}')"))
        return {'applied':apply,'pending_memberships':len(pending),'inserted_memberships':len(pending) if apply else 0,'total_memberships':len(members)}

def prepare():
    from shapely.geometry import shape,Point
    from shapely.ops import unary_union
    scopepath=ROOT/'data/assessment_context/ili-balkhash-full-scope.json';scope=read(scopepath)
    boundarypath=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson';sha=digest(boundarypath)
    if sha!=scope['boundary']['sha256']:raise ValueError('Boundary changed')
    basin=unary_union([shape(f['geometry']) for f in read(boundarypath)['features']]);members={};sources=[proof(scopepath),proof(boundarypath)]
    for m in scope['canonical_members']:
        e=m['evidence']
        if 'longitude' in e:
            if e.get('boundary_sha256')!=sha or not basin.covers(Point(e['longitude'],e['latitude'])):raise ValueError('Reviewed point outside basin')
        elif not e.get('source_proofs') and not e.get('sources'):raise ValueError('Membership lacks point or source proof')
        members[m['entity_id']]={'entity_id':m['entity_id'],'membership_basis':m['membership_basis'],
            'evidence':{'publication':proof(scopepath),'original_evidence':e},
            'metadata':{k:v for k,v in m.items() if k not in ['entity_id','membership_basis','evidence']}}
    climate=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate'
    cm=read(climate/'manifest.json');cp=read(climate/'station-provenance-manifest.json')
    if cm['boundary_sha256']!=sha:raise ValueError('Climate boundary mismatch')
    for a in cp['artifacts']:
        if digest(ROOT/a['path'])!=a['sha256']:raise ValueError('Station evidence changed')
        sources.append(a)
    stations=read(climate/'basin-meteo-stations.geojson')['features'];registry=read(climate/'dwh-station-identity-registry.json')
    bycode={str(r['station_id']):r for r in registry}
    if len(stations)!=38 or len(bycode)!=38:raise ValueError('Expected38 exact station identities')
    for f in stations:
        p=f['properties'];r=bycode[str(p['station_id'])]
        if r['coordinates']!=f['geometry']['coordinates'] or not basin.covers(shape(f['geometry'])):raise ValueError('Station coordinate proof mismatch')
        id=r['canonical_entity_id']
        members[id]={'entity_id':id,'membership_basis':'EXACT_PROVIDER_STATION_CODE_AND_COORDINATE_IN_CONNECTED_BASIN',
            'evidence':{'publication':proof(climate/'station-provenance-manifest.json'),'station_id':str(p['station_id']),'coordinates':r['coordinates'],'coordinate_source_url':p['coordinate_source_url']},
            'metadata':{'entity_type':'meteorological_station','canonical_name':r['canonical_name'],'country_code':'KZ','zone_id':r['zone_id'],'reference_layer_only':False}}
    sources.extend([proof(climate/'basin-meteo-stations.geojson'),proof(climate/'station-provenance-manifest.json')])
    china=ROOT/'output/basin-coverage/continuation-20261118/china-hydropower';cm=read(china/'manifest.json')
    if cm['boundary_sha256']!=sha:raise ValueError('China scope mismatch')
    for a in cm['sources']+cm['artifacts']:
        if digest(ROOT/a['path'])!=a['sha256']:raise ValueError('China source proof changed')
        sources.append(a)
    features=read(china/'candidates.geojson')['features'];canonical=read(china/'canonical-entities.json')
    if len(features)!=14 or len(canonical)!=14:raise ValueError('Expected14 reviewed Chinese identities')
    canonical_ids={r['row']['entity_id'] for r in canonical}
    for f in features:
        p=f['properties'];id=p['proposed_entity_id']
        if id not in canonical_ids or not basin.covers(shape(f['geometry'])):raise ValueError('Chinese identity or point outside reviewed basin')
        evidence={'publication':proof(china/'manifest.json'),'candidates':proof(china/'candidates.geojson'),'gem_location_id':p['gem_location_id'],'identity_basis':p['identity_basis'],'coordinate_accuracy':p['location_accuracy_source'],'coordinates':f['geometry']['coordinates']}
        if id in members:members[id]['evidence']['additional_china_review']=evidence;members[id]['metadata']['country_code']='CN'
        else:members[id]={'entity_id':id,'membership_basis':'REVIEWED_GEM_IDENTITY_AND_PROVIDER_COORDINATE_IN_CONNECTED_BASIN','evidence':evidence,
            'metadata':{'entity_type':'hydropower_plant','canonical_name':p['name'],'country_code':'CN','facility_scope':'INDIVIDUAL_PLANT','reference_layer_only':False,'coordinate_accuracy':p['location_accuracy_source'],'lifecycle_status':p['status_source_snapshot']}}
    sources.extend([proof(china/'manifest.json'),proof(china/'canonical-entities.json')])
    return {'scope_id':SCOPE,'boundary_sha256':sha,'members':sorted(members.values(),key=lambda m:m['entity_id']),'sources':sources}

def snapshot(c):
    rows=[dict(r) for r in c.execute(text('SELECT * FROM bridge_hydro_scope_entity ORDER BY entity_id')).mappings()]
    return {'legacy_count':len(rows),'legacy_sha256':hashlib.sha256(json.dumps(rows,sort_keys=True,default=str).encode()).hexdigest(),
            'observations':c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one(),'entities':c.execute(text('SELECT count(*) FROM dim_entity')).scalar_one()}

def main():
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');args=p.parse_args();payload=prepare();OUT.mkdir(parents=True,exist_ok=True)
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:before=snapshot(c)
        result=ingest_memberships(db,payload['scope_id'],payload['boundary_sha256'],payload['members'],apply=args.apply)
        if args.apply:
            replay=ingest_memberships(db,payload['scope_id'],payload['boundary_sha256'],payload['members'],apply=True)
            with db.connect() as c:
                after=snapshot(c)
                actual=set(c.execute(text('SELECT entity_id FROM bridge_basin_scope_entity WHERE scope_id=:scope'),{'scope':SCOPE}).scalars())
                expected={m['entity_id'] for m in payload['members']}
                if actual!=expected or before!=after or replay['inserted_memberships']:raise ValueError('Membership/legacy preservation/replay failed')
                counts={v:c.execute(text('SELECT count(*) FROM '+v)).scalar_one() for v in ['vw_connected_basin_entities','vw_connected_basin_observations']}
                direct=c.execute(text('SELECT count(*) FROM fact_observation WHERE entity_id IN (SELECT entity_id FROM bridge_basin_scope_entity WHERE scope_id=:scope)'),{'scope':SCOPE}).scalar_one()
                if counts['vw_connected_basin_entities']!=len(expected) or counts['vw_connected_basin_observations']!=direct:raise ValueError('View cardinality differs')
            result.update(status='APPLIED_VERIFIED',replay=replay,before=before,after=after,exact_membership_verified=len(expected),view_counts=counts)
        else:result.update(status='DRY_RUN_VALIDATED',before=before)
        (OUT/'membership-payload.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf8')
        result.update(payload_sha256=digest(OUT/'membership-payload.json'),boundary_sha256=payload['boundary_sha256'])
        (OUT/('ingestion.json' if args.apply else 'dry-run.json')).write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))
    finally:db.dispose()

if __name__=='__main__':main()
