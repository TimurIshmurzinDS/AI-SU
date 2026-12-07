"""Versioned bounded MODIS annual ET / eight-day snow refresh, using existing kernels."""
from pathlib import Path
from datetime import date,datetime,timedelta,timezone
import json,sys,subprocess,uuid,hashlib
PROJECT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(PROJECT))
from scripts.ingest_basin_geoai_context import digest,validate,ingest
from scripts.ingest_water_energy_context import checked_rows,et_metrics,snow_summary
from .kazhydromet_hydro_refresh import immutable_json
from .gdo_refresh import verify_context,reject_period_duplicates
from .full_run import RunLock
BASE=PROJECT/'output/basin-coverage/geoai-20261117'
NAMESPACE=PROJECT/'AI-For-Energy-parser/storage/orchestration/modis-refresh-runs'


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))


def validate_request(dataset,year):
    if dataset not in ('et','snow') or isinstance(year,bool) or not isinstance(year,int) or not 2000<=year<date.today().year:raise ValueError('Choose ET/snow and a completed year since2000')
    return dataset,year


def periods_for_year(year):return [(date(year,1,1)+timedelta(days=8*i)).isoformat() for i in range(46)]


def scope_definition(scope_manifest=None):
    from scripts.basin_analysis_scope import load_analysis_scope
    path=Path(scope_manifest) if scope_manifest else None
    if path is not None and not path.is_absolute():path=PROJECT/path
    return load_analysis_scope(path,resolution=500)


def checked_manifest(path,dataset,year,scope_manifest=None):
    data=read(path);scope=scope_definition(scope_manifest);boundary=scope['boundary_path'];zones=scope['zones_path']
    if data['boundary_sha256']!=scope['boundary_sha256'] or data['zones_sha256']!=digest(zones) or (scope_manifest and data.get('scope_id')!=scope['scope_id']):raise ValueError('Geometry proof mismatch')
    if dataset=='et' and year not in data['actual_years']:raise ValueError('Requested annual ET absent')
    if dataset=='snow' and data['year']!=year:raise ValueError('Requested snow year differs')
    sources=[s for s in data['sources'] if f'.A{year}' in s['item_id']]
    expected_layers={'ET_500m','PET_500m','ET_QC_500m'} if dataset=='et' else {'Maximum_Snow_Extent','Eight_Day_Snow_Cover'}
    pairs={(s['item_id'],s['layer']) for s in sources}
    if not sources or len(pairs)!=len(sources) or any({s['layer']for s in sources if s['item_id']==item}!=expected_layers for item in {s['item_id']for s in sources}):raise ValueError('Incomplete native source bands')
    relevant=[]
    for a in data['artifacts']:
        if 'year' in a and a['year']!=year:continue
        relevant.append(a)
    for item in sources+relevant:
        p=(PROJECT/item.get('path',item.get('local_path'))).resolve()
        if not p.is_relative_to(PROJECT) or digest(p)!=item['sha256']:raise ValueError('Native or artifact hash mismatch')
    from scripts.build_basin_modis_et import select_latest_versions
    catalog_path=path.parent/'catalog.geojson'
    if not any((PROJECT/a['path']).resolve()==catalog_path.resolve() for a in relevant):raise ValueError('Catalog proof missing')
    selected,_=select_latest_versions([i for i in read(catalog_path)['features']if f'.A{year}' in i['id']])
    if {i['id']for i in selected}!={s['item_id']for s in sources}:raise ValueError('Selected catalog/source inventory differs')
    temporal_path=path.parent/('source-temporal-coverage.json'if dataset=='et'else'temporal-coverage.json')
    if not any((PROJECT/a['path']).resolve()==temporal_path.resolve()for a in relevant):raise ValueError('Temporal coverage proof missing')
    temporal=read(temporal_path)
    acquisitions={i['id'].split('.')[1]for i in selected}
    for acquisition in acquisitions:
        items=[i for i in selected if i['id'].split('.')[1]==acquisition]
        if {i['id'].split('.')[2]for i in items}!=({'h22v04','h23v04'} if scope_manifest else {'h22v04','h23v04','h24v04'}):raise ValueError('Missing reviewed basin native tile')
        intervals={(i['properties'].get('start_datetime'),i['properties'].get('end_datetime'))for i in items}
        if len(intervals)!=1 or any(v is None for v in next(iter(intervals))):raise ValueError('Source tile periods differ/missing')
        start,end=next(iter(intervals))
        matching=[p for p in temporal if (p.get('year')==year if dataset=='et'else p['period_start']==start[:10])]
        if len(matching)!=1 or matching[0]['source_start']!=start or matching[0]['source_end']!=end:raise ValueError('Temporal coverage differs from native catalog source interval')
    if dataset=='snow':
        temporal=read(path.parent/'temporal-coverage.json')
        starts=[p['period_start']for p in temporal]
        if len(starts)!=46 or set(starts)!=set(periods_for_year(year)):raise ValueError('Incomplete46period snow cycle')
    return data,{'native_sources_verified':len(sources),'derived_artifacts_verified':len(relevant),'manifest_sha256':digest(path)}


def cached_payload(dataset,year,data,scope_manifest=None):
    source=(PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118/modis-context' if scope_manifest else BASE/'water-energy')/'dwh-context-payload.json'
    receipt=read(source.parent/'dwh-context-ingestion.json')
    if digest(source)!=receipt['payload_sha256']:raise ValueError('Historical context payload changed')
    original=read(source)
    selected={a['sha256'] for a in data['artifacts'] if (a.get('year')==year if dataset=='et' else 'period_start' in a)}
    if dataset=='snow':selected.add(digest(PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118/modis-context/annual-snow-summary.json' if scope_manifest else BASE/'modis-snow-2024/annual-context-summary.json'))
    assets=[a for a in original['assets'] if a['sha256'] in selected];ids={a['asset_id']for a in assets}
    if len(assets)!=(1 if dataset=='et' else 47):raise ValueError('Historical requested assets missing')
    payload={k:original[k]for k in ('scope_id','boundary_sha256')};payload.update(assets=assets,records=[r for r in original['records'] if r['asset_id']in ids])
    if len(payload['records'])!=scope_definition(scope_manifest)['zone_count']*(4 if dataset=='et' else 186):raise ValueError('Historical requested context incomplete')
    validate(payload,PROJECT);return payload


def new_payload(path,dataset,year,data,scope_manifest=None):
    scope=scope_definition(scope_manifest);ids=set(scope['zone_ids'])
    from scripts.ingest_modis_scope_context import zone_rows,reference_id
    def checked(rows):return zone_rows(rows,ids,scope['aggregate_id'])
    assets=[];records=[]
    def add_asset(proof):
        sha=proof['sha256'];period=str(proof.get('period_start',proof.get('year',year)))
        identity=f"modis|{scope['scope_id']}|{dataset}|{period}|{sha}" if scope_manifest else f"modis|{dataset}|{period}|{sha}"
        aid='asset_'+hashlib.sha256(identity.encode()).hexdigest()[:32]
        if any(a['asset_id']==aid for a in assets):raise ValueError('Duplicate period asset')
        assets.append({'asset_id':aid,'path':Path(proof['path']).as_posix(),'sha256':sha,'source_url':data['source_url'],
            'metadata':{'dataset_label':data['dataset'],'source_manifest_path':path.relative_to(PROJECT).as_posix(),'source_manifest_sha256':digest(path),'boundary_sha256':data['boundary_sha256'],'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','limitations':data['limitations']}})
        return aid
    def add(row,aid,values,start,end,extra=None):
        for metric,(value,unit)in values.items():records.append({'reference_feature_id':reference_id(row['zone_id']),'asset_id':aid,'metric':metric,'value_numeric':value,'unit':unit,
            'metadata':{'dataset_label':data['dataset'],'period_start':start,'period_end':end,'display_on_map':False,'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','resolution_m':500,'limitations':data['limitations'],**(extra or {})}})
    if dataset=='et':
        periods=[p for p in read(path.parent/'source-temporal-coverage.json')if p['year']==year]
        if len(periods)!=1:raise ValueError('ETsourceperiodmissing/duplicate')
        start,end=periods[0]['source_start'][:10],periods[0]['source_end'][:10]
        if date.fromisoformat(start).year!=year or date.fromisoformat(end).year!=year or start>end:raise ValueError('ET source dates differ')
        proofs=[a for a in data['artifacts']if a.get('year')==year]
        if len(proofs)!=1:raise ValueError('ETderived raster missing/duplicate')
        aid=add_asset(proofs[0])
        for row in checked([r for r in data['records']if r['year']==year]):add(row,aid,et_metrics(row,start,end),start,end,{'conversion':'1kg/m2 water=1mm','annualized':False,'not_open_water_evaporation':True,'qc_semantics':'Percent growing-season days with interpolated LAI/FPAR inputs'})
    else:
        for start in periods_for_year(year):
            proofs=[a for a in data['artifacts']if a.get('period_start')==start]
            if len(proofs)!=1:raise ValueError('Snowderivedperiod missing/duplicate')
            aid=add_asset(proofs[0]);end=min(date.fromisoformat(start)+timedelta(days=7),date(year,12,31)).isoformat()
            for row in checked([r for r in data['records']if r['period_start']==start]):
                n=row['grid_pixels'];values={'modis_snow_observed_fraction':(row['snow_fraction_of_observed_land'],'fraction'),'modis_snow_valid_fraction':(row['observed_land_pixels']/n if n else None,'fraction'),'modis_snow_cloud_fraction':(row['cloud_pixels']/n if n else None,'fraction'),'modis_lake_ice_fraction':(row['lake_ice_pixels']/n if n else None,'fraction')}
                add(row,aid,values,start,end)
        summary=snow_summary([r for r in data['records'] if r['zone_id'] in ids]);summary_path=path.parent/'annual-context-summary.json'
        immutable_json(summary_path,{'source_manifest_sha256':digest(path),'method':'Unweighted mean46eight-day maximum-extent fractions; missing periods excluded, not daily/SWE','zones':summary})
        aid=add_asset({'path':summary_path.relative_to(PROJECT).as_posix(),'sha256':digest(summary_path)})
        for identifier,row in summary.items():add({'zone_id':identifier},aid,{'modis_snow_observed_fraction_mean':(row['snow_fraction_mean'],'fraction'),'modis_snow_valid_fraction_mean':(row['observed_fraction_mean'],'fraction')},f'{year}-01-01',f'{year}-12-31',{'nonmissing_snow_periods':row['nonmissing_snow_periods'],'composite_periods':46,'aggregation':'Unweighted mean8-day maximum extent, not daily cover or SWE'})
    payload={'scope_id':scope['scope_id'],'boundary_sha256':data['boundary_sha256'],'assets':assets,'records':records};validate(payload,PROJECT);return payload


def run(dataset,year,output,*,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    validate_request(dataset,year);folder=Path(output).resolve()
    if folder==NAMESPACE or not folder.is_relative_to(NAMESPACE) or ((allow_download or load_dwh)and not apply):raise ValueError('Named MODIS version/explicit apply required')
    cached=(dataset=='et' and year<=2025)or(dataset=='snow' and year==2024)
    original=BASE/('modis-annual-et' if dataset=='et' else 'modis-snow-2024')/'manifest.json'
    scope=scope_definition(scope_manifest)
    if scope_manifest:original=PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118'/('modis-annual-et' if dataset=='et' else 'modis-snow-2024')/'manifest.json'
    kernel=PROJECT/f'scripts/build_basin_modis_{dataset}.py'
    proofs=[Path(__file__),Path(__file__).with_name('gdo_refresh.py'),kernel,PROJECT/'scripts/build_basin_modis_et.py',PROJECT/'scripts/ingest_water_energy_context.py',PROJECT/'scripts/ingest_basin_geoai_context.py',PROJECT/'data/assessment_context/ili-balkhash-full-scope.json',PROJECT/'data/assessment_context/ili_balkhash_connected_basin.geojson',PROJECT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson']
    if scope_manifest:
        proofs=[p for p in proofs if p.name not in ('ili-balkhash-full-scope.json','ili_balkhash_connected_basin.geojson','ili-balkhash-connected-subbasins-l7.geojson')]
        proofs.extend([scope['manifest_path'],scope['boundary_path'],scope['zones_path'],PROJECT/'scripts/basin_analysis_scope.py',PROJECT/'scripts/ingest_modis_scope_context.py'])
    if cached:proofs.extend([original,PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118/modis-context/dwh-context-payload.json' if scope_manifest else BASE/'water-energy/dwh-context-payload.json'])
    plan={'scope_id':scope['scope_id'],'dataset':dataset,'year':year,'cached_historical_assets':cached,'proofs':[{'path':p.relative_to(PROJECT).as_posix(),'sha256':digest(p)}for p in dict.fromkeys(proofs)]}
    with RunLock(PROJECT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        immutable_json(folder/'request-plan.json',plan)
        if not apply:return {'status':'PLANNED','dataset':dataset,'year':year,'cached_historical_assets':cached,'output':str(folder)}
        receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
        committed=False
        try:
            path=original if cached else folder/'publication/manifest.json'
            if not path.exists():
                if not allow_download:raise ValueError('Explicit download required for uncached year')
                subprocess.run([sys.executable,str(kernel),'--year',str(year),'--output',str(path.parent),'--raw',str(folder/'raw'),'--allow-download']+(['--scope-manifest',str(scope['manifest_path'])] if scope_manifest else []),cwd=PROJECT,check=True,timeout=7200)
            data,proof=checked_manifest(path,dataset,year,scope_manifest);payload=cached_payload(dataset,year,data,scope_manifest)if cached else new_payload(path,dataset,year,data,scope_manifest)
            immutable_json(folder/'dwh-context-payload.json',payload)
            result={'status':'SUCCEEDED','dataset':dataset,'year':year,'source_audit':proof,'context_rows':len(payload['records']),'assets':len(payload['assets']),'destination':'DWH'if load_dwh else 'LOCAL_VERSIONED_PUBLICATION_NOT_DWH','payload_sha256':digest(folder/'dwh-context-payload.json')}
            if load_dwh:
                from backend.analytics.service import engine
                from sqlalchemy import text
                db=engine()
                try:
                    with db.connect()as c:
                        old=c.execute(text("SELECT reference_feature_id,asset_id,metric,metadata FROM fact_basin_geoai_context WHERE scope_id=:scope AND metric LIKE 'modis_%'"),{'scope':payload['scope_id']}).mappings().all();reject_period_duplicates(payload['records'],old)
                        before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                    first=ingest(payload,db,apply=True);committed=True;verified=verify_context(payload,db);replay=ingest(payload,db,apply=True)
                    with db.connect()as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                    if before!=after or replay['inserted_context']:raise ValueError('Observation preservation/replay failed')
                    result.update(first_apply=first,replay=replay,readback=verified,observations_before=before,observations_after=after)
                finally:db.dispose()
            immutable_json(receipt,result);return {**result,'receipt_path':str(receipt)}
        except Exception as exc:
            from .basin_profile import redact
            immutable_json(receipt,{'status':'COMMITTED_READBACK_FAILED' if committed else 'FAILED','message':redact(str(exc)),'error_type':type(exc).__name__});raise
