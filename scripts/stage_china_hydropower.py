"""Stage source-qualified Chinese hydropower candidates; never mutate DWH/ontology."""
import argparse,hashlib,json,math
from pathlib import Path
from datetime import datetime,timezone
import pandas as pd
from shapely.geometry import Point,shape,mapping
from shapely.ops import unary_union

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/basin-coverage/continuation-20261118/china-hydropower'
SHA='3cc41e9ff691e96e972bf2a02d1f27132855b9293a72d17914c50daabca51796'
SOURCE=ROOT/f'AI-For-Energy-parser/storage/bronze/objects/3c/{SHA}/original.xlsx'
REVIEWED={'L100000600875':'ent_9ee23bea5f388b402b2708a92bd4ae9a',
          'L100000601043':'ent_6361c14470e6b252d430d0869f9e6ba3',
          'L100000601238':'ent_4dfdfecab9a90186042b414da8d827b1'}

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')

def select_rows(rows,basin):
    accepted=[];rejected=[]
    for row in rows:
        if 'China' not in (row.get('Country/Area 1'),row.get('Country/Area 2')):continue
        try:
            lon=float(row['Longitude']);lat=float(row['Latitude'])
            if not(math.isfinite(lon) and math.isfinite(lat) and -180<=lon<=180 and -90<=lat<=90):raise ValueError()
        except (ValueError,TypeError,KeyError):
            rejected.append({'gem_unit_id':row.get('GEM unit ID'),'reason':'MISSING_OR_INVALID_COORDINATES'});continue
        if basin.covers(Point(lon,lat)):accepted.append(row)
        else:rejected.append({'gem_unit_id':row.get('GEM unit ID'),'reason':'OUTSIDE_CONNECTED_BASIN'})
    return accepted,rejected

def identity_candidate(row,provider_map,reviewed):
    code=row['GEM location ID'];a=provider_map.get(code);b=reviewed.get(code)
    if a and b and a!=b:raise ValueError('Provider and explicit reviewed identity conflict')
    return {'canonical_entity_id':a or b,
        'identity_basis':'EXACT_GEM_LOCATION_ID' if a else ('EXPLICIT_REVIEWED_CHINESE_NAME_AND_LOCALITY_CROSSWALK' if b else 'NEW_SOURCE_IDENTITY_CANDIDATE'),
        'proposed_entity_id':a or b or 'ent_'+hashlib.sha256(('gem-hydropower-location/v1:'+code).encode()).hexdigest()[:32],
        'coordinate_status':'SOURCE_EXACT_NOT_INDEPENDENTLY_VALIDATED' if row.get('Location Accuracy')=='exact' else 'SOURCE_APPROXIMATE_NOT_VALIDATED'}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check-db',action='store_true');args=parser.parse_args()
    if digest(SOURCE)!=SHA:raise ValueError('Source snapshot checksum mismatch')
    bp=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson';scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))
    if digest(bp)!=scope['boundary']['sha256']:raise ValueError('Boundary checksum mismatch')
    basin=unary_union([shape(f['geometry']) for f in json.loads(bp.read_text(encoding='utf8'))['features']])
    frame=pd.read_excel(SOURCE,sheet_name='Data');rows=json.loads(frame.to_json(orient='records',date_format='iso'))
    for i,row in enumerate(rows,2):row['_excel_row']=i
    selected,rejected=select_rows(rows,basin)
    canonical=[json.loads(l) for l in (ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl').open(encoding='utf8')]
    live=None
    if args.check_db:
        import sys
        sys.path.insert(0,str(ROOT))
        from backend.analytics.service import engine
        from sqlalchemy import text
        db=engine()
        with db.connect() as c:
            live=[dict(r) for r in c.execute(text("select entity_id,canonical_name,entity_type,metadata from dim_entity where entity_type='hydropower_plant'")).mappings()]
        db.dispose();canonical=live;save(OUT/'existing-dwh-hpp-identities.json',live)
    by_gem={}
    for e in canonical:
        meta=e.get('metadata')or{}
        if isinstance(meta,str):meta=json.loads(meta)
        code=meta.get('gem_location_id')
        if code:
            if code in by_gem and by_gem[code]!=e['entity_id']:raise ValueError('Ambiguous existing provider identity')
            by_gem[code]=e['entity_id']
    known_ids={e['entity_id'] for e in canonical}
    if live is not None and not set(REVIEWED.values()).issubset(known_ids):raise ValueError('Reviewed canonical IDs absent from DWH')
    zones=json.loads((ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson').read_text(encoding='utf8'))['features']
    features=[]
    for row in selected:
        p=Point(row['Longitude'],row['Latitude']);identity=identity_candidate(row,by_gem,REVIEWED)
        conflicts=[]
        if row['GEM location ID']=='L100000601043':conflicts.append({'parameter':'installed_capacity_mw','snapshot':220,'existing_primary_source_values':[240,240.4],'resolution':'KEEP_SOURCE_QUALIFIED_NO_OVERWRITE'})
        if row['GEM location ID']=='L100000601238':conflicts.append({'parameter':'installed_capacity_mw','snapshot':135,'existing_primary_source_values':[180],'resolution':'KEEP_SOURCE_QUALIFIED_NO_OVERWRITE'})
        properties={**identity,'gem_location_id':row['GEM location ID'],'gem_unit_id':row['GEM unit ID'],
            'name':row['Project Name'],'name_local':row['Project Name (local lang/script)'],'country_code':'CN',
            'status_source_snapshot':row['Status'],'status_asof_research':row['Date Last Researched'],
            'capacity_mw_source_snapshot':row['Capacity (MW)'],'technology_source_snapshot':row['Technology Type'],
            'river_source_snapshot':row['River / Watercourse'],'local_area_source_snapshot':row['Local Area 1'],
            'location_accuracy_source':row['Location Accuracy'],'source_wiki_url':row['Wiki URL'],
            'source_asset_id':'asset_03b311318b514317bc0600a805968890','source_sha256':SHA,
            'source_path':SOURCE.relative_to(ROOT).as_posix(),'source_sheet':'Data','source_excel_row':row['_excel_row'],
            'zone_ids':[str(z['properties']['HYBAS_ID']) for z in zones if shape(z['geometry']).covers(p)],
            'geometry_semantics':'Provider facility location point; not a reservoir or building footprint',
            'registration_status':'STAGED_REVIEW_REQUIRED','conflicts':conflicts}
        features.append({'type':'Feature','id':row['GEM location ID'],'geometry':mapping(p),'properties':properties})
    save(OUT/'source-selected-rows.json',selected);save(OUT/'excluded-china-rows.json',rejected)
    save(OUT/'candidates.geojson',{'type':'FeatureCollection','features':features})
    original_manifest=ROOT/'AI-For-Energy-parser/storage/bronze/manifests/2026/08/26/ing_9feaae8ecd5e4661941511bd7017798d.json'
    save(OUT/'snapshot-origin-manifest.json',json.loads(original_manifest.read_text(encoding='utf8')))
    manifest={'status':'STAGED_NOT_APPLIED','generated_at':datetime.now(timezone.utc).isoformat(),'boundary_sha256':digest(bp),
        'global_snapshot_rows':len(rows),'china_snapshot_rows':len(selected)+len(rejected),'basin_candidates':len(features),
        'new_identity_candidates':sum(f['properties']['canonical_entity_id'] is None for f in features),
        'existing_reviewed_crosswalks':sum(f['properties']['canonical_entity_id'] is not None for f in features),
        'provider_exact_points':sum(r['Location Accuracy']=='exact' for r in selected),
        'provider_approximate_points':sum(r['Location Accuracy']!='exact' for r in selected),
        'status_counts':dict(pd.Series([r['Status'] for r in selected]).value_counts().astype(int).to_dict()),
        'live_dwh_duplicate_check':live is not None,'source_url':None,'source_origin':'EXISTING_MANUAL_IMPORT_NOT_NEW_DOWNLOAD',
        'provider_reference_url':'https://globalenergymonitor.org/projects/global-hydropower-tracker/',
        'sources':[{'path':SOURCE.relative_to(ROOT).as_posix(),'sha256':SHA,'asset_id':'asset_03b311318b514317bc0600a805968890'},
                   {'path':original_manifest.relative_to(ROOT).as_posix(),'sha256':digest(original_manifest)}],
        'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)} for p in [OUT/'source-selected-rows.json',OUT/'excluded-china-rows.json',OUT/'candidates.geojson',OUT/'snapshot-origin-manifest.json']],
        'limitations':['Snapshot status is dated and not verified current operation.','Approximate points are not promoted to validated physical geometry.','No fuzzy identity merge or coordinate inference.','Plant points are not reservoir polygons.','GEM inventory is not an exhaustive basin plant census.','Existing capacity conflicts remain unresolved and source-qualified.']}
    save(OUT/'manifest.json',manifest);print(json.dumps({k:v for k,v in manifest.items() if k not in ['artifacts','sources','limitations']}))

if __name__=='__main__':main()
