"""Bounded versioned HLS/Landsat MNDWI using the existing native QA kernel."""
from pathlib import Path
from datetime import datetime,timezone
import json,sys,hashlib,uuid
PROJECT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(PROJECT))
from scripts import build_basin_water_indices as kernel
from scripts.ingest_basin_geoai_context import ingest,validate,digest
from scripts.ingest_water_energy_context import checked_rows,water_index_metrics
from .kazhydromet_hydro_refresh import immutable_json,validate_period
from .gdo_refresh import verify_context
from .full_run import RunLock
STORE=PROJECT/'AI-For-Energy-parser/storage/orchestration/water-index-refresh-runs'


def read(p):return json.loads(Path(p).read_text(encoding='utf8'))


def checked_request(dataset,start,end,max_scenes):
    if dataset not in kernel.COLLECTIONS:raise ValueError('Supported sources: hls, landsat')
    start,end=validate_period(start,end)
    if isinstance(max_scenes,bool) or not isinstance(max_scenes,int) or not 1<=max_scenes<=128:raise ValueError('Scene cap must be1?128')
    return {'dataset':dataset,'start':start,'end':end,'max_scenes':max_scenes}


def asset_identity(dataset,start,end,sha):
    return 'asset_'+hashlib.sha256(f'water-index-nativeqa-v1|{dataset}|{start}|{end}|{sha}'.encode()).hexdigest()[:32]


def reject_period_duplicates(planned,existing):
    keys={(r['metadata']['dataset_label'],r['metadata']['period_start'],r['metadata']['period_end']):r['asset_id']for r in planned}
    for row in existing:
        md=row['metadata']if isinstance(row['metadata'],dict)else json.loads(row['metadata'])
        key=(md.get('dataset_label'),md.get('period_start'),md.get('period_end'))
        if key in keys and row['asset_id']!=keys[key] and md.get('supersedes_asset_id')!=keys[key]:
            raise ValueError('Different immutable asset already represents this provider/period')


def prepare(folder,dataset,start,end,*,historical=False,scope_manifest=None):
    path=folder/'manifest.json';data=read(path)
    if data['dataset']!=kernel.COLLECTIONS[dataset] or data['period_start']!=start or data['period_end']!=end:raise ValueError('Source publication identity differs')
    if scope_manifest is not None:
        from scripts.ingest_scope_static_context import prepare as scoped_prepare
        return scoped_prepare(scope_manifest,path,dataset)
    boundary=PROJECT/'data/assessment_context/ili_balkhash_connected_basin.geojson';zones=PROJECT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    if digest(boundary)!=data['boundary_sha256'] or digest(zones)!=data['zones_sha256']:raise ValueError('Publication geometry differs')
    ids={str(f['properties']['HYBAS_ID'])for f in read(zones)['features']}
    if len(ids)!=193:raise ValueError('Expected193zones')
    for proof in data['sources']+data['artifacts']:
        source=(PROJECT/proof['path']).resolve()
        if not source.is_relative_to(PROJECT) or digest(source)!=proof['sha256']:raise ValueError('Source checksum mismatch')
    rasters=[a for a in data['artifacts']if a['role']=='mndwi']
    if len(rasters)!=1:raise ValueError('Expected one MNDWI raster')
    artifact=rasters[0]
    if historical:
        savedpath=PROJECT/'output/basin-coverage/geoai-20261117/water-energy/dwh-context-payload.json'
        receipt=read(savedpath.with_name('dwh-context-ingestion.json'))
        if digest(savedpath)!=receipt['payload_sha256']:raise ValueError('Historical payload proof changed')
        saved=read(savedpath)
        aid='asset_'+artifact['sha256'][:32]
        assets=[a for a in saved['assets']if a['asset_id']==aid];records=[r for r in saved['records']if r['asset_id']==aid]
        if len(assets)!=1 or len(records)!=386:raise ValueError('Historical payload incomplete')
        for a in assets:
            md=a['metadata'];manifest=(PROJECT/md['source_manifest_path']).resolve()
            if manifest!=path.resolve() or digest(manifest)!=md['source_manifest_sha256']:raise ValueError('Historical manifest proof differs')
        payload={**saved,'assets':assets,'records':records}
    else:
        aid=asset_identity(dataset,start,end,artifact['sha256'])
        common={'dataset_label':data['dataset_label'],'source_manifest_path':path.relative_to(PROJECT).as_posix(),
            'source_manifest_sha256':digest(path),'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','limitations':data['limitations']}
        asset={'asset_id':aid,'path':artifact['path'],'sha256':artifact['sha256'],'source_url':data['source_url'],'metadata':common}
        records=[]
        for row in checked_rows(data['records'],ids):
            md={**common,'period_start':start,'period_end':end,'display_on_map':False,'not_discharge_or_water_level':True,
                'source_footprint_fraction':row['source_footprint_fraction'],'valid_pixels':row['valid_pixels'],'grid_pixels':row['grid_pixels'],
                'qa_policy':data['qa_policy'],'resampling':data['resampling'],'resolution_m':300}
            for metric,(value,unit)in water_index_metrics(row).items():
                records.append({'reference_feature_id':'HydroBASINS:'+row['zone_id'],'asset_id':aid,'metric':metric,'value_numeric':value,'unit':unit,'metadata':md})
        payload={'scope_id':'ili-balkhash-connected-v1','boundary_sha256':data['boundary_sha256'],'assets':[asset],'records':records}
    validate(payload,PROJECT)
    return payload


def run(dataset,start,end,output,*,max_scenes=128,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    request=checked_request(dataset,start,end,max_scenes);folder=Path(output).resolve()
    if folder==STORE or not folder.is_relative_to(STORE):raise ValueError('Use a named water-index-refresh-runs version')
    if (allow_download or load_dwh)and not apply:raise ValueError('Explicit apply required')
    proofs=[Path(__file__),Path(kernel.__file__),PROJECT/'scripts/ingest_basin_geoai_context.py',PROJECT/'scripts/ingest_water_energy_context.py',
        PROJECT/'scripts/build_basin_additional_rasters.py',PROJECT/'scripts/build_basin_geoai_rasters.py',Path(__file__).with_name('gdo_refresh.py'),
        PROJECT/'data/assessment_context/ili-balkhash-full-scope.json',PROJECT/'data/assessment_context/ili_balkhash_connected_basin.geojson',
        PROJECT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson',PROJECT/'output/geoai-baseline/dem-basin-300m.tif']
    from scripts.basin_analysis_scope import load_analysis_scope
    analysis=load_analysis_scope(scope_manifest)
    proofs += [analysis['manifest_path'],analysis['boundary_path'],analysis['zones_path'],PROJECT/'scripts/basin_analysis_scope.py',PROJECT/'scripts/ingest_scope_static_context.py']
    plan={**request,'scope_id':analysis['scope_id'],'inputs':[{'path':p.relative_to(PROJECT).as_posix(),'sha256':digest(p)}for p in proofs]}
    with RunLock(PROJECT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        immutable_json(folder/'request-plan.json',plan)
        if not apply:return {'status':'PLANNED','output':str(folder),**request}
        receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
        committed=False
        try:
            historical=(start,end)==('2024-06-01','2024-09-30')
            publication=kernel.BASE/dataset if historical else folder/'publication'
            if scope_manifest is not None:
                baseline=PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118/water-indices'/dataset
                publication=baseline if historical and analysis['scope_id']=='balkhash-alakol-kz-v1' else folder/'publication'
            if not(publication/'manifest.json').exists():
                if historical:raise ValueError('Historical publication missing')
                if publication.exists():raise ValueError('Partial output retained; use new named version')
                kernel.run(dataset,start=start,end=end,output=publication,allow_download=allow_download,max_scenes=max_scenes,**({"scope_manifest":scope_manifest} if scope_manifest is not None else {}))
            actual_scenes=read(publication/'manifest.json')['selected_scenes']
            if actual_scenes>max_scenes:raise ValueError('Published scene count exceeds requested cap')
            payload=prepare(publication,dataset,start,end,historical=historical,**({"scope_manifest":scope_manifest} if scope_manifest is not None else {}))
            immutable_json(folder/'dwh-context-payload.json',payload)
            result={'status':'VERIFIED_LOCAL','dataset':dataset,'start':start,'end':end,'records':len(payload['records']),
                'historical_publication_adopted':historical,'effective_scene_count':actual_scenes,'max_scenes':max_scenes,'publication_path':(publication/'manifest.json').relative_to(PROJECT).as_posix(),
                'publication_sha256':digest(publication/'manifest.json'),'destination':'DWH'if load_dwh else 'LOCAL_VERSIONED_PUBLICATION'}
            if load_dwh:
                from backend.analytics.service import engine
                from sqlalchemy import text
                db=engine()
                try:
                    with db.connect()as c:
                        rows=list(c.execute(text("SELECT asset_id,metadata FROM fact_basin_geoai_context WHERE scope_id=:scope AND metric='mndwi_mean'"),{'scope':payload['scope_id']}).mappings())
                        reject_period_duplicates(payload['records'],rows)
                        before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                    first=ingest(payload,db,apply=True);committed=True;verified=verify_context(payload,db);replay=ingest(payload,db,apply=True)
                    with db.connect()as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                    if before!=after or replay['inserted_context']!=0:raise ValueError('Instrument facts/replay invariant failed')
                    result.update(status='APPLIED_VERIFIED',first_apply=first,replay=replay,readback=verified,observations_before=before,observations_after=after)
                finally:db.dispose()
            immutable_json(receipt,result);return {**result,'receipt_path':str(receipt)}
        except Exception as exc:
            from .basin_profile import redact
            immutable_json(receipt,{'status':'COMMITTED_READBACK_FAILED' if committed else 'FAILED_NO_COMMIT','dwh_commit_completed':committed,'error':redact(str(exc))});raise


def register_command(app):
    import typer
    @app.command('basin-water-index-refresh')
    def command(dataset:str=typer.Option(...,'--dataset'),start:str=typer.Option(...,'--start'),end:str=typer.Option(...,'--end'),
        output:Path=typer.Option(...,'--output'),max_scenes:int=typer.Option(128,'--max-scenes'),apply:bool=typer.Option(False,'--apply'),
        allow_download:bool=typer.Option(False,'--allow-download'),load_dwh:bool=typer.Option(False,'--load-dwh'),scope_manifest:Path=typer.Option(None,'--scope-manifest')):
        from .basin_profile import redact
        try:result=run(dataset,start,end,output,max_scenes=max_scenes,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}));raise typer.Exit(1)from exc
        typer.echo(json.dumps(result))
