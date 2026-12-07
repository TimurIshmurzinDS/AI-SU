"""Add Kazakhstan-only reviewed membership and reference topology, never copy facts."""
import argparse,hashlib,json,sys
from pathlib import Path
from sqlalchemy import MetaData,Table,select,text
from shapely.geometry import shape,Point
from shapely.ops import unary_union
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from backend.analytics.basin_scope import KAZAKHSTAN_SCOPE as SCOPE,load_scope,checked_artifact
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/dwh-scope'

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def digest(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def proof(p):return {'path':Path(p).relative_to(ROOT).as_posix(),'sha256':digest(p)}
def canonical_sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def reviewed_point_member(member,basin,boundary_sha):
    if member.get('country')=='China' or member.get('country_code')=='CN':return None
    e=member.get('evidence',{})
    if 'longitude' not in e or 'latitude' not in e:return None
    if not basin.covers(Point(e['longitude'],e['latitude'])):return None
    return {'entity_id':member['entity_id'],'membership_basis':'SOURCE_COORDINATE_IN_KAZAKHSTAN_MANAGEMENT_BASIN',
        'evidence':{'boundary_sha256':boundary_sha,'original_point_evidence':e},
        'metadata':{**{k:v for k,v in member.items() if k not in {'entity_id','membership_basis','evidence'}},'country_code':'KZ'}}

def immutable_rows(c,table,rows,scope,keys,*,allow_additional_existing=False):
    existing={tuple(r[k] for k in keys):dict(r) for r in c.execute(select(table).where(table.c.scope_id==scope)).mappings()}
    additions=[];seen=set()
    for row in rows:
        key=tuple(row[k] for k in keys)
        if key in seen:raise ValueError('Duplicate scoped row')
        seen.add(key)
        if key in existing:
            if any(existing[key][k]!=v for k,v in row.items()):raise ValueError('Immutable scoped row conflict')
        else:additions.append(row)
    if set(existing)-seen and not allow_additional_existing:raise ValueError('Unexpected existing scoped rows')
    for i in range(0,len(additions),500):c.execute(table.insert(),additions[i:i+500])
    return len(additions)

def prepare():
    scope=load_scope(SCOPE);sha=scope['boundary']['sha256']
    basin=unary_union([shape(f['geometry']) for f in checked_artifact(scope['boundary'])['features']])
    manifest_path=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json'
    registry_path=ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl'
    registry={r['entity_id']:r for r in map(json.loads,registry_path.read_text(encoding='utf8').splitlines())}
    oldpath=ROOT/'data/assessment_context/ili-balkhash-full-scope.json';old=read(oldpath)
    members={};refs=[];edges=[];conflicts=[];sources=[proof(manifest_path),proof(registry_path),proof(oldpath)]
    for member in old['canonical_members']:
        candidate=reviewed_point_member(member,basin,sha)
        if candidate:members[candidate['entity_id']]=candidate
    def edge(subject,predicate,obj,evidence):
        evidence={**evidence,'boundary_sha256':sha,'scope_id':SCOPE,'causal_inference_allowed':False}
        row={'scope_id':SCOPE,'subject_id':subject,'predicate':predicate,'object_id':obj,'evidence_json':evidence}
        row['edge_sha256']=canonical_sha(row);edges.append(row)
    for artifact in scope['references']:
        data=checked_artifact(artifact);source=artifact['source_name'];field=artifact['feature_id_field']
        if len(data['features'])!=artifact['count']:raise ValueError('Reference count differs')
        sources.append({'path':artifact['path'],'sha256':artifact['sha256']})
        ids={str(f['properties'][field]) for f in data['features']}
        for f in data['features']:
            props=f['properties'];identifier=str(props[field]);ref=source+':'+identifier
            kind=f"subbasin_l{artifact['level']}" if source=='HydroBASINS' else 'river_reach' if source=='HydroRIVERS' else 'reservoir_polygon' if props.get('Lake_type')==2 else 'lake_polygon'
            refs.append({'scope_id':SCOPE,'reference_feature_id':ref,'source_name':source,'source_feature_id':identifier,
                'feature_type':kind,'geometry':f['geometry'],'properties':props,'source_asset_id':'source:'+artifact['source_sha256'],
                'source_sha256':artifact['source_sha256'],'boundary_sha256':sha,'membership_method':'SOURCE_GEOMETRY_CLIPPED_TO_KAZAKHSTAN_MANAGEMENT_BOUNDARY'})
            target=str(props.get('NEXT_DOWN',''))
            if source in {'HydroBASINS','HydroRIVERS'} and target in ids and target!=identifier and int(props.get('ENDO',0) or 0)!=2:
                edge(ref,'SOURCE_NEXT_DOWN',source+':'+target,{'source_url':artifact['source_url'],'source_sha256':artifact['source_sha256'],
                    'artifact_sha256':artifact['sha256'],'source_field':'NEXT_DOWN','source_value':props['NEXT_DOWN'],
                    'applicability':'REFERENCE_ROUTING_NOT_MEASURED_FLOW; CLIPPED_SCOPE_ENDPOINTS; NO_VIRTUAL_OR_PROXIMITY_LINK'})
            if source=='HydroLAKES':
                for entity in registry.values():
                    meta=entity.get('metadata',{})
                    if str(meta.get('hydrolakes_id'))!=identifier:continue
                    if meta.get('country')=='China':raise ValueError('China canonical identity conflicts with Kazakhstan lake source ID')
                    rep=shape(f['geometry']).representative_point()
                    original={k:meta.get(k) for k in ['longitude','latitude','geonames_id','source_url']}
                    conflict=not all(original.get(k) is not None for k in ['longitude','latitude']) or not shape(f['geometry']).covers(Point(original['longitude'],original['latitude']))
                    evidence={'source_url':artifact['source_url'],'source_sha256':artifact['source_sha256'],'artifact_sha256':artifact['sha256'],
                        'source_feature_id':identifier,'match_method':'STABLE_HYDROLAKES_ID','boundary_sha256':sha}
                    members[entity['entity_id']]={'entity_id':entity['entity_id'],'membership_basis':'EXACT_HYDROLAKES_ID_AND_CLIPPED_POLYGON',
                        'evidence':evidence,'metadata':{'entity_type':entity['entity_type'],'canonical_name':entity['canonical_name'],'country_code':'KZ',
                        'reference_layer_only':True,'display_location':{'longitude':rep.x,'latitude':rep.y,'basis':'REPRESENTATIVE_POINT_OF_SOURCE_POLYGON_NOT_MEASURED_LOCATION'},
                        'canonical_point_conflict':conflict}}
                    edge(entity['entity_id'],'SOURCE_ID_HAS_REFERENCE_GEOMETRY',ref,evidence)
                    if conflict:conflicts.append({'entity_id':entity['entity_id'],'hydrolakes_id':identifier,'original_metadata':original,
                        'resolution':'SOURCE_ID_POLYGON_USED_IN_THIS_SCOPE; ORIGINAL_CANONICAL_METADATA_RETAINED','source_polygon':evidence})
    zones=checked_artifact(scope['zones'])
    for f in zones['features']:
        props=f['properties']
        if props.get('source_class')!='management_residual':continue
        identifier=props['reference_feature_id']
        refs.append({'scope_id':SCOPE,'reference_feature_id':identifier,'source_name':'KazakhstanManagementResidual','source_feature_id':props['zone_id'],
            'feature_type':'management_residual','geometry':f['geometry'],'properties':props,'source_asset_id':'derived:'+scope['zones']['sha256'],
            'source_sha256':scope['zones']['sha256'],'boundary_sha256':sha,'membership_method':'EXPLICIT_MANAGEMENT_AREA_OUTSIDE_HYDROBASINS_PARTITION'})
    hydro=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-hydro';hm=read(hydro/'manifest.json')
    stationpath=hydro/'stations.json'
    stationproof=next(a for a in hm['artifacts'] if a['path'].endswith('/stations.json'))
    if digest(stationpath)!=stationproof['sha256']:raise ValueError('Station identity archive changed')
    sources.extend([proof(stationpath),hm['registry_source']]);unresolved=[]
    for station in read(stationpath):
        if station['source_basin']!='BALHASH-ALAKOL':raise ValueError('Station belongs to another management basin')
        entity=registry.get(station.get('canonical_entity_id'))
        if not entity:unresolved.append(station);continue
        if entity.get('metadata',{}).get('country')=='China':raise ValueError('China station identity in official KZ archive')
        members[entity['entity_id']]={'entity_id':entity['entity_id'],'membership_basis':'OFFICIAL_PROVIDER_WATER_MANAGEMENT_BASIN_ASSIGNMENT',
            'evidence':{'registry_source':hm['registry_source'],'station_identity_snapshot':stationproof,'provider_station_code':station['station_code'],
                'provider_basin':'BALHASH-ALAKOL','boundary_sha256':sha,'coordinates_verified':False,
                'limitation':'Administrative water-management assignment; no reach connectivity or coordinates inferred'},
            'metadata':{'canonical_name':entity['canonical_name'],'entity_type':'hydrological_station','country_code':'KZ','reference_layer_only':False}}
    # Exact code/coordinate evidence for existing meteorological stations, independently re-clipped.
    climate=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate'
    cp=climate/'basin-meteo-stations.geojson';ip=climate/'dwh-station-identity-registry.json'
    identities={str(r['station_id']):r for r in read(ip)}
    sources.extend([proof(cp),proof(ip)])
    for f in read(cp)['features']:
        if not basin.covers(shape(f['geometry'])):continue
        r=identities[str(f['properties']['station_id'])]
        if r['coordinates']!=f['geometry']['coordinates']:raise ValueError('Meteo identity coordinates changed')
        members[r['canonical_entity_id']]={'entity_id':r['canonical_entity_id'],'membership_basis':'EXACT_PROVIDER_CODE_AND_COORDINATE_IN_KAZAKHSTAN_MANAGEMENT_BASIN',
            'evidence':{'station_id':str(r['station_id']),'coordinates':r['coordinates'],'source':proof(cp),'identity_registry':proof(ip),'boundary_sha256':sha},
            'metadata':{'canonical_name':r['canonical_name'],'entity_type':'meteorological_station','country_code':'KZ','reference_layer_only':False}}
    for sourceproof in sources:
        if digest(ROOT/sourceproof['path'])!=sourceproof['sha256']:raise ValueError('Source proof changed during preparation')
    return {'scope_id':SCOPE,'boundary_sha256':sha,'sources':sources,'members':sorted(members.values(),key=lambda r:r['entity_id']),
        'references':refs,'edges':edges,'identity_conflicts':conflicts,'unresolved_zero_observation_station_identities':unresolved,
        'limitations':['Point or management-basin membership does not establish gauge-to-reach connectivity.','SOURCE_NEXT_DOWN is source reference routing, not observed discharge.',
            'No hydropower potential is calculated without independently sourced discharge, head, units and applicable time periods.']}

def ingest(db,payload,apply=False):
    with db.connect() as c:
        transaction=c.begin();md=MetaData()
        before={name:c.execute(text('SELECT count(*) FROM '+name)).scalar_one() for name in ['fact_observation','bridge_hydro_scope_entity']}
        counts={}
        for name,key,rows in [
            ('bridge_basin_scope_entity',['entity_id'],[{**m,'scope_id':SCOPE,'boundary_sha256':payload['boundary_sha256']} for m in payload['members']]),
            ('reviewed_basin_reference_feature',['reference_feature_id'],payload['references']),
            ('bridge_reviewed_basin_topology',['subject_id','predicate','object_id'],payload['edges'])]:
            table=Table(name,md,autoload_with=c)
            counts[name]=immutable_rows(c,table,rows,SCOPE,key)
        after={name:c.execute(text('SELECT count(*) FROM '+name)).scalar_one() for name in before}
        if before!=after:raise ValueError('Observation or legacy membership count changed')
        if apply:transaction.commit()
        else:transaction.rollback()
        return {'status':'APPLIED' if apply else 'ROLLED_BACK_VALIDATION','inserted':counts,'before':before,'after':after}

def main():
    p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--check-db',action='store_true');a=p.parse_args()
    payload=prepare();OUT.mkdir(parents=True,exist_ok=True)
    target=OUT/'payload-v2.json';raw=json.dumps(payload,ensure_ascii=False,indent=2)
    if target.exists() and target.read_text(encoding='utf8')!=raw:raise ValueError('Existing scoped payload immutable')
    if not target.exists():target.write_text(raw,encoding='utf8')
    result={'status':'PREPARED','members':len(payload['members']),'references':len(payload['references']),'edges':len(payload['edges']),
        'payload':proof(target),'unresolved_zero_observation_station_codes':[s['station_code'] for s in payload['unresolved_zero_observation_station_identities']]}
    if a.apply or a.check_db:
        from backend.analytics.service import engine
        db=engine()
        try:
            result['ingestion']=ingest(db,payload,a.apply)
            if a.apply:result['replay']=ingest(db,payload,False)
        finally:db.dispose()
    receipt=OUT/('ingestion.json' if a.apply else 'dry-run.json');receipt.write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))
if __name__=='__main__':main()
