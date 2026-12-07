"""Immutable monthly CHIRPS area context; never instrument observations."""
from pathlib import Path
import argparse
import calendar
import json
import math
import sys
from datetime import date
from sqlalchemy import text, bindparam

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest, ingest, validate, SOURCE_ID, source_descriptor
from scripts.basin_analysis_scope import load_analysis_scope

FOLDER=ROOT/'output/basin-coverage/continuation-20261118/chirps-context'
PUBLICATION=ROOT/'data/assessment_context/ili_balkhash_precipitation.json'
BOUNDARY=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
ZONES=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
METRICS=('chirps_monthly_precipitation_mm','chirps_monthly_valid_area_fraction')


def immutable_json(path,value):
    raw=json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False).encode('utf8')
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError('Immutable output conflict: '+str(path))
    else:
        with path.open('xb') as f:f.write(raw)


def build_records(publication,assets,zones,*,aggregate_id='ili-balkhash-full-basin',reference_ids=None):
    rows=[];basin=[];seen=set()
    for observation in publication['observations']:
        zone=str(observation['zone_id']);month=observation['month'];key=(zone,month)
        if key in seen:raise ValueError('Duplicate zone/month')
        seen.add(key)
        if month not in assets:raise ValueError('Unknown month')
        asset=assets[month]
        if observation['source_window_sha256']!=asset['sha256']:raise ValueError('Source window mismatch')
        for field,upper in [('precipitation_mm',None),('valid_area_fraction',1)]:
            v=observation[field]
            if v is not None and (isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) or v<0 or (upper is not None and v>upper)):
                raise ValueError('Invalid '+field)
        if zone==aggregate_id:basin.append(observation);continue
        if zone not in zones:raise ValueError('Unknown zone')
        start=date.fromisoformat(month+'-01');end=start.replace(day=calendar.monthrange(start.year,start.month)[1])
        metadata={'dataset_label':'CHIRPS v3.0 monthly final','dataset_id':'chirps-v3-monthly-final',
                  'period_start':start.isoformat(),'period_end':end.isoformat(),'display_on_map':False,
                  'measurement_basis':'GRIDDED_PRECIPITATION_ESTIMATE_NOT_RUNOFF',
                  'aggregation':publication['aggregation'],'source_observation':observation,
                  'temporal_basis':'calendar_month_total','station_measurement':False}
        for metric,field,unit in [(METRICS[0],'precipitation_mm','mm'),(METRICS[1],'valid_area_fraction','fraction')]:
            rows.append({'reference_feature_id':reference_ids[zone] if reference_ids else 'HydroBASINS:'+zone,'asset_id':asset['asset_id'],
                         'metric':metric,'value_numeric':observation[field],'unit':unit,'metadata':metadata})
    expected={(z,m) for z in zones|{aggregate_id} for m in assets}
    if seen!=expected:raise ValueError('Incomplete zone/month matrix')
    return rows,basin


def prepare(publication=PUBLICATION,*,scope_manifest=None):
    publication=Path(publication).resolve()
    if not publication.is_relative_to(ROOT):raise ValueError('Publication outside workspace')
    p=json.loads(publication.read_text(encoding='utf8'))
    scope=load_analysis_scope(scope_manifest) if scope_manifest else None
    boundary=scope['boundary_path'] if scope else BOUNDARY
    zones_path=scope['zones_path'] if scope else ZONES
    if digest(boundary)!=p['geometry_sha256'] or digest(zones_path)!=p['zones_sha256']:raise ValueError('Geometry proof mismatch')
    zones=set(scope['zone_ids']) if scope else {str(f['properties']['HYBAS_ID']) for f in json.loads(ZONES.read_text(encoding='utf8'))['features']}
    if not scope and len(zones)!=193:raise ValueError('Expected 193 reviewed zones')
    if scope and p.get('scope_id')!=scope['scope_id']:raise ValueError('Publication scope mismatch')
    assets={}
    for source in p['sources']:
        if source['month'] in assets:raise ValueError('Duplicate source month')
        source=dict(source)
        if 'archive_path' not in source:
            candidates=list((ROOT/'AI-For-Energy-parser/storage/evidence/chirps_v3').glob('chirps-v3-'+source['month']+'-*.tif'))
            matches=[path for path in candidates if digest(path)==source['window_sha256']]
            if len(matches)!=1:raise ValueError('Cannot resolve unique archived window by original SHA')
            source['archive_path']=matches[0].relative_to(ROOT).as_posix()
        if 'complete_source_sha256' in source and 'complete_source_archive_path' not in source:
            candidate=ROOT/'AI-For-Energy-parser/storage/evidence/chirps_v3/sources'/('chirps-v3.0.'+source['month'].replace('-','.')+'.cog')
            source['complete_source_archive_path']=candidate.relative_to(ROOT).as_posix()
        for path_key,sha_key in [('archive_path','window_sha256'),('complete_source_archive_path','complete_source_sha256')]:
            if path_key=='complete_source_archive_path' and path_key not in source:
                if sha_key in source:raise ValueError('Missing complete source archive')
                continue  # Older COG range reads archived only the exact regional window.
            path=(ROOT/source[path_key]).resolve()
            if not path.is_relative_to(ROOT) or digest(path)!=source[sha_key]:raise ValueError('Source pixel proof mismatch')
        sha=source['window_sha256']
        identity=__import__('hashlib').sha256((scope['scope_id']+':'+sha).encode()).hexdigest() if scope else sha
        assets[source['month']]={'asset_id':'asset_'+identity[:32],'path':source['archive_path'],'sha256':sha,
            'source_url':source['source_url'],'metadata':{'dataset_id':'chirps-v3-monthly-final','source':source,
            'zones_sha256':p['zones_sha256'],'aggregation':p['aggregation'],
            'publication_sha256':digest(publication),'publication_path':publication.relative_to(ROOT).as_posix()}}
    records,basin=build_records(p,assets,zones,aggregate_id=scope['aggregate_id'] if scope else 'ili-balkhash-full-basin',
        reference_ids={z:('HydroBASINS:'+z if z.isdigit() else z)for z in zones} if scope else None)
    payload={'scope_id':scope['scope_id'] if scope else 'ili-balkhash-connected-v1','boundary_sha256':p['geometry_sha256'],
             'assets':list(assets.values()),'records':records}
    validate(payload,ROOT)
    return payload,{'status':'EXISTING_LOCAL_PUBLICATION_NOT_REFERENCE_CONTEXT',
                    'reason':'Whole basin is not an L7 reviewed reference; existing precipitation API serves these aggregates.',
                    'publication_sha256':digest(publication),'observations':basin}


def check_duplicates(payload,connection):
    existing=connection.execute(text("SELECT reference_feature_id,asset_id,metric,metadata FROM fact_basin_geoai_context WHERE scope_id=:scope AND (metric LIKE 'chirps_%' OR metadata->>'dataset_id'='chirps-v3-monthly-final')"),{'scope':payload['scope_id']}).mappings()
    planned={(r['reference_feature_id'],r['metric'],r['metadata']['period_start']):r['asset_id'] for r in payload['records']}
    for old in existing:
        metadata=old['metadata'] if isinstance(old['metadata'],dict) else json.loads(old['metadata'])
        key=(old['reference_feature_id'],old['metric'],metadata.get('period_start'))
        if key in planned and planned[key]!=old['asset_id']:raise ValueError('Conflicting CHIRPS source for existing zone/metric/period')


def readback(payload,db):
    ids=[a['asset_id'] for a in payload['assets']]
    with db.connect() as c:
        if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
        check_duplicates(payload,c)
        rows=c.execute(text('SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND asset_id IN :ids').bindparams(bindparam('ids',expanding=True)),{'scope':payload['scope_id'],'ids':ids}).mappings().all()
        docs={r['asset_id']:dict(r) for r in c.execute(text('SELECT * FROM dim_document WHERE asset_id IN :ids').bindparams(bindparam('ids',expanding=True)),{'ids':ids}).mappings()}
    actual={(r['reference_feature_id'],r['asset_id'],r['metric']):r for r in rows}
    if len(actual)!=len(payload['records']):raise ValueError('Context readback count mismatch')
    for expected in payload['records']:
        row=actual.get((expected['reference_feature_id'],expected['asset_id'],expected['metric']))
        if row is None or any(row[k]!=v for k,v in expected.items()) or row['boundary_sha256']!=payload['boundary_sha256']:raise ValueError('Exact context readback mismatch')
    for a in payload['assets']:
        expected={'source_id':source_descriptor(payload['scope_id'])['source_id'],'original_filename':Path(a['path']).name,'source_url':a['source_url'],
                  'detected_format':Path(a['path']).suffix.lstrip('.'),'sha256':a['sha256'],'bronze_path':a['path'],
                  'metadata':{**a['metadata'],'boundary_sha256':payload['boundary_sha256'],'artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}
        if a['asset_id'] not in docs or any(docs[a['asset_id']][k]!=v for k,v in expected.items()):raise ValueError('Exact document readback mismatch')
    return {'context_rows_exactly_compared':len(rows),'documents_verified':len(docs)}


def main():
    global FOLDER
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group();mode.add_argument('--apply',action='store_true');mode.add_argument('--verify-only',action='store_true')
    parser.add_argument('--publication',type=Path,default=PUBLICATION);parser.add_argument('--scope-manifest',type=Path);parser.add_argument('--folder',type=Path,default=FOLDER)
    args=parser.parse_args();FOLDER=args.folder;payload,basin=prepare(args.publication,scope_manifest=args.scope_manifest)
    immutable_json(FOLDER/'dwh-context-payload.json',payload);immutable_json(FOLDER/'basin-aggregates.json',basin)
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:
            check_duplicates(payload,c)
            before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
        result=readback(payload,db) if args.verify_only else ingest(payload,db,apply=args.apply)
        if args.apply:result.update(readback(payload,db))
        with db.connect() as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
        if before!=after:raise ValueError('Instrument observation count changed')
        result.update(status='VERIFIED' if args.apply or args.verify_only else 'VERIFIED_IMPORT_READY',
                      fact_observation_count_before=before,fact_observation_count_after=after,
                      payload_sha256=digest(FOLDER/'dwh-context-payload.json'),basin_aggregates_local_only=len(basin['observations']))
        filename='dwh-readback-verification.json' if args.verify_only else 'dwh-context-ingestion.json' if args.apply else 'dry-run.json'
        if args.apply:
            target=FOLDER/filename
            if target.exists():
                old=json.loads(target.read_text(encoding='utf8'))
                if old['payload_sha256']!=result['payload_sha256']:raise ValueError('Applied receipt payload conflict')
                (FOLDER/'replay-verification.json').write_text(json.dumps(result,indent=2),encoding='utf8')
            else:immutable_json(target,result)
        else:(FOLDER/filename).write_text(json.dumps(result,indent=2),encoding='utf8')
        print(json.dumps(result))
    finally:db.dispose()


if __name__=='__main__':main()
