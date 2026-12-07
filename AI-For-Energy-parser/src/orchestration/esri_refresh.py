"""Repeatable Esri annual land-cover context via the existing basin kernel."""
from pathlib import Path
from datetime import date,datetime,timezone
import hashlib,json,sys,uuid
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from scripts import build_basin_additional_rasters as kernel
from scripts.ingest_water_energy_context import esri_metrics,checked_rows
from scripts.ingest_basin_geoai_context import validate,ingest
from scripts.ingest_chirps_basin_context import readback
from .basin_refresh import write_immutable
from .basin_profile import redact
from .full_run import RunLock
SCOPE='ili-balkhash-connected-v1'
STORE=ROOT/'AI-For-Energy-parser/storage/orchestration/esri-refresh'


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))


def validate_year(year,*,today=None):
    if type(year) is not int or not 2017<=year<(today or date.today()).year:raise ValueError('Esri needs a completed year from 2017; provider availability is checked separately')
    return year


def payload_for(path,year,*,scope_manifest=None):
    if scope_manifest is not None:
        from scripts.ingest_scope_static_context import prepare
        data=read(path)
        if data["year"]!=year or data["collection"]!=kernel.COLLECTIONS["esri"]:raise ValueError("Source year or collection changed")
        return prepare(scope_manifest,path,"esri")
    data=read(path);boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson';zones=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    scope=read(ROOT/'data/assessment_context/ili-balkhash-full-scope.json')
    if kernel.digest(boundary)!=scope['boundary']['sha256'] or kernel.digest(zones)!='e951c887ff7b4aeeb053b375ef99f8b37e163ace375d55059979dd1a695745e1':raise ValueError('Reviewed basin geometry changed')
    if data['year']!=year or data['collection']!=kernel.COLLECTIONS['esri'] or data['boundary_sha256']!=kernel.digest(boundary) or data['zones_sha256']!=kernel.digest(zones):raise ValueError('Source year, collection or geometry changed')
    ids={str(f['properties']['HYBAS_ID']) for f in read(zones)['features']}
    if len(ids)!=193:raise ValueError('Expected 193 reviewed zones')
    proofs=[{'path':data['raster_path'],'sha256':data['raster_sha256']},{'path':data['catalog_path'],'sha256':data['catalog_sha256']}]+data['sources']
    for proof in proofs:
        p=(ROOT/proof.get('path',proof.get('local_path'))).resolve()
        if not p.is_relative_to(ROOT) or kernel.digest(p)!=proof['sha256']:raise ValueError('Source artifact checksum changed')
    catalog=read(ROOT/data['catalog_path'])
    if not catalog.get('complete_pagination'):raise ValueError('Incomplete source catalog')
    from shapely.geometry import shape
    from shapely.ops import unary_union
    basin=unary_union([shape(f['geometry']) for f in read(boundary)['features']])
    items=kernel.select_items(catalog['features'],basin,'esri',year)
    expected={i['id']:i['assets']['data']['href'] for i in items}
    if len(data['sources'])!=len(expected) or {p['item_id']:p['source_url'] for p in data['sources']}!=expected:raise ValueError('Selected native tile sources differ')
    # Existing snapshots retain their published content IDs and exact visibility.
    # Future periods use period+collection+content IDs even for identical rasters.
    original=path.resolve()==(kernel.BASE/f'esri-{year}/manifest.json').resolve()
    sha=data['raster_sha256'];aid='asset_'+(sha[:32] if original else hashlib.sha256(f'esri-v02|{year}|{sha}'.encode()).hexdigest()[:32])
    label=data['dataset'];limitations=data.get('limitations',[])
    asset={'asset_id':aid,'path':data['raster_path'],'sha256':sha,'source_url':data['source_url'],'metadata':{
        'dataset_label':label,'source_manifest_path':path.relative_to(ROOT).as_posix(),'source_manifest_sha256':kernel.digest(path),'boundary_sha256':data['boundary_sha256'],
        'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','limitations':limitations}}
    metadata={'dataset_label':label,'period_start':f'{year}-01-01','period_end':f'{year}-12-31','display_on_map':original and year==2023,
        'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','resolution_m':data['analysis_resolution_m'],'limitations':limitations,
        'classification_cloud_class_retained':True,'not_validated_change_detection':True}
    records=[{'reference_feature_id':'HydroBASINS:'+row['zone_id'],'asset_id':aid,'metric':metric,'value_numeric':value,'unit':unit,'metadata':metadata}
        for row in checked_rows(data['records'],ids) for metric,(value,unit) in esri_metrics(row).items()]
    payload={'scope_id':SCOPE,'boundary_sha256':data['boundary_sha256'],'assets':[asset],'records':records}
    validate(payload,ROOT);return payload


def reject_period_conflicts(payload,db):
    from sqlalchemy import text
    planned={(r['reference_feature_id'],r['metric'],r['metadata']['period_start']):r['asset_id'] for r in payload['records']}
    with db.connect() as c:
        for row in c.execute(text("SELECT reference_feature_id,asset_id,metric,metadata FROM fact_basin_geoai_context WHERE scope_id=:scope AND metric LIKE 'esri_%'"),{'scope':payload['scope_id']}).mappings():
            key=(row['reference_feature_id'],row['metric'],row['metadata'].get('period_start'))
            if key in planned and row['asset_id']!=planned[key]:raise ValueError('Conflicting existing land-cover period; no overwrite or duplicate allowed')


def run(year,*,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    if (allow_download or load_dwh) and not apply:raise ValueError('Download or DWH loading requires --apply')
    year=validate_year(year)
    baseline=kernel.BASE/f'esri-{year}/manifest.json'
    dependencies=[Path(__file__),Path(kernel.__file__),ROOT/'scripts/ingest_water_energy_context.py',ROOT/'scripts/ingest_basin_geoai_context.py',ROOT/'scripts/ingest_chirps_basin_context.py',ROOT/'data/assessment_context/ili-balkhash-full-scope.json',ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson',ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson']
    scope_id=SCOPE
    if scope_manifest is not None:
        from scripts.basin_analysis_scope import load_analysis_scope
        analysis=load_analysis_scope(scope_manifest);scope_id=analysis['scope_id']
        baseline=ROOT/f'output/basin-coverage/balkhash-alakol-kz-20261118/esri/esri-{year}/manifest.json' if scope_id=='balkhash-alakol-kz-v1' else STORE/'no-baseline'/scope_id/str(year)/'manifest.json'
        dependencies += [analysis['manifest_path'],analysis['boundary_path'],analysis['zones_path'],ROOT/'scripts/basin_analysis_scope.py',ROOT/'scripts/ingest_scope_static_context.py']
    if baseline.exists():dependencies.append(baseline)
    plan={'scope_id':scope_id,'year':year,'collection':kernel.COLLECTIONS['esri'],'load_dwh':load_dwh,'inputs':[{'path':p.relative_to(ROOT).as_posix(),'sha256':kernel.digest(p)} for p in dependencies]}
    version=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()[:20];folder=STORE/version
    with RunLock(ROOT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        write_immutable(folder/'request.json',plan)
        if not apply:return {'status':'PLANNED','output':str(folder),**plan}
        receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex+'.json');committed=False
        try:
            source=baseline if baseline.exists() else folder/'publication/manifest.json'
            if not source.exists():kernel.run('esri',year,output=source.parent,allow_download=allow_download,**({'scope_manifest':scope_manifest} if scope_manifest is not None else {}))
            payload=payload_for(source,year,**({"scope_manifest":scope_manifest} if scope_manifest is not None else {}));write_immutable(folder/'payload.json',payload)
            result={'status':'VERIFIED_LOCAL','year':year,'context_rows':len(payload['records']),'source_manifest_sha256':kernel.digest(source),'output':str(folder),'receipt_path':str(receipt)}
            if load_dwh:
                from backend.analytics.service import engine
                db=engine()
                try:
                    reject_period_conflicts(payload,db)
                    result['ingestion']=ingest(payload,db,apply=True);committed=True
                    if scope_manifest is not None:
                        from scripts.ingest_scope_static_context import verify as checked_readback
                    else:checked_readback=readback
                    result['readback']=checked_readback(payload,db)
                    result['replay']=ingest(payload,db,apply=True)
                    if result['replay']['inserted_context']:raise ValueError('Replay inserted duplicate context')
                    result['replay_readback']=checked_readback(payload,db);result['status']='APPLIED_VERIFIED'
                finally:db.dispose()
            write_immutable(receipt,result);return result
        except Exception as exc:
            write_immutable(receipt,{'status':'FAILED','committed':committed,'error':redact(str(exc))});raise
