"""Versioned annual GDO SPI-1 refresh using the existing native-grid kernel."""
from pathlib import Path
from datetime import date,datetime,timezone
import json,sys,hashlib,zipfile,time,uuid
PROJECT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(PROJECT))
from scripts import build_gdo_spi_basin as kernel
from scripts.ingest_basin_continuation import prepare as context_prepare
from scripts.ingest_basin_geoai_context import ingest,digest
from .kazhydromet_hydro_refresh import immutable_json
from .full_run import RunLock
NAMESPACE=PROJECT/'AI-For-Energy-parser/storage/orchestration/gdo-refresh-runs'
ORIGINAL=PROJECT/'output/basin-coverage/continuation-20261118/water-sources'


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))


def validate_year(year,*,today=None):
    today=today or date.today()
    if isinstance(year,bool) or not isinstance(year,int) or year<1950 or year>=today.year:
        raise ValueError('Only complete calendar years from1950; actual provider availability checked separately')
    return year


def year_url(year):
    validate_year(year)
    original=read(ORIGINAL/'gdo-archive-provenance.json')['source_url']
    expected='https://drought.emergency.copernicus.eu/data/Drought_Observatories_datasets/GDO_ERA5_Standardized_Precipitation_Index_SPI1/ver2-0-0/'
    if original!=expected+'spa01_m_gdo_20240101_20241221_t.zip':raise ValueError('Reviewed source route changed')
    return expected+f'spa01_m_gdo_{year}0101_{year}1221_t.zip'


def checked_period(tags,year):
    result=kernel.source_period(tags)
    if date.fromisoformat(result['period_start']).year!=year:raise ValueError('Source year differs from request')
    return result


def check_periods(starts,year):
    expected={f'{year}-{m:02d}-{d:02d}'for m in range(1,13)for d in (1,11,21)}
    if len(starts)!=36 or set(starts)!=expected:raise ValueError('Incomplete or duplicate annual source periods')


def reject_period_duplicates(planned,existing):
    keys={(r['reference_feature_id'],r['metric'],r['metadata']['period_start']):r['asset_id']for r in planned}
    for row in existing:
        metadata=row['metadata'] if isinstance(row['metadata'],dict) else json.loads(row['metadata'])
        key=(row['reference_feature_id'],row['metric'],metadata.get('period_start'))
        if key in keys and row['asset_id']!=keys[key]:raise ValueError('Conflicting GDO asset for existing zone/metric/period')


def audit_archive(proof,year):
    import rasterio
    path=(PROJECT/proof['path']).resolve()
    if not path.is_relative_to(PROJECT) or digest(path)!=proof['sha256'] or path.stat().st_size!=proof['bytes']:raise ValueError('Archive proof mismatch')
    periods=[];grid=None
    with zipfile.ZipFile(path) as archive:
        members=[n for n in archive.namelist()if n.endswith('.tif')]
        if len(set(members))!=len(members) or len(members)!=36 or 'copyright.txt' not in archive.namelist():raise ValueError('Unexpected archive members')
        for member in members:
            if Path(member).name!=member:raise ValueError('Unexpected nested source path')
            with rasterio.open('/vsizip/'+path.as_posix()+'/'+member)as src:
                tags=src.tags();current=(src.transform,src.crs,src.width,src.height)
                if src.crs.to_epsg()!=4326 or src.res!=(.25,.25) or src.dtypes!=('float32',) or src.transform.b or src.transform.d:raise ValueError('Unexpected native source grid')
                if tags.get('07_DATA_UOM')!='dimensionless' or tags.get('28_PRODUCT_VERSION')!='2.0.0':raise ValueError('Unexpected source units/version')
                if grid is not None and current!=grid:raise ValueError('Changed source grid within year')
                grid=current;periods.append(checked_period(tags,year)['period_start'])
    check_periods(periods,year)
    return {'status':'VERIFIED','source_sha256':proof['sha256'],'periods':sorted(periods),'source_grid':'EPSG:4326 0.25degrees float32'}


def acquire(folder,year,allow_download):
    if year==2024:
        proof=read(ORIGINAL/'gdo-archive-provenance.json')
    else:
        proof_path=folder/'archive-provenance.json'
        if proof_path.exists():proof=read(proof_path)
        else:
            if not allow_download:raise ValueError('Archive not cached; explicit --allow-download required')
            import requests
            target=folder/f'gdo-spi1-{year}.zip';temporary=target.with_suffix('.download-partial')
            if target.exists() or temporary.exists():raise ValueError('Unverified partial source retained; use another output version')
            started=time.monotonic();size=0
            with requests.get(year_url(year),stream=True,timeout=(30,90))as response:
                response.raise_for_status()
                with temporary.open('xb')as stream:
                    for chunk in response.iter_content(1024*1024):
                        size+=len(chunk)
                        if size>500_000_000 or time.monotonic()-started>900:raise ValueError('Archive exceeds bounded size/time')
                        stream.write(chunk)
            if not zipfile.is_zipfile(temporary):raise ValueError('Source response is not a ZIP archive')
            temporary.rename(target)
            proof={'source_url':year_url(year),'path':target.relative_to(PROJECT).as_posix(),'sha256':digest(target),'bytes':size}
    if proof['source_url']!=year_url(year):raise ValueError('Archive URL differs from request')
    audit=audit_archive(proof,year)
    immutable_json(folder/'archive-provenance.json',proof);immutable_json(folder/'source-audit.json',audit)
    return proof


def verify_context(payload,db):
    from sqlalchemy import text,bindparam
    from scripts.ingest_basin_geoai_context import source_descriptor
    SOURCE_ID=source_descriptor(payload["scope_id"])["source_id"]
    ids=[a['asset_id']for a in payload['assets']]
    with db.connect()as c:
        if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
        rows=[dict(row)for row in c.execute(text('SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND asset_id IN :ids').bindparams(bindparam('ids',expanding=True)),{'scope':payload['scope_id'],'ids':ids}).mappings()]
        docs={row['asset_id']:dict(row)for row in c.execute(text('SELECT * FROM dim_document WHERE asset_id IN :ids').bindparams(bindparam('ids',expanding=True)),{'ids':ids}).mappings()}
    key=lambda r:(r['reference_feature_id'],r['asset_id'],r['metric'])
    expected=[{**r,'scope_id':payload['scope_id'],'boundary_sha256':payload['boundary_sha256']}for r in payload['records']]
    if sorted(rows,key=key)!=sorted(expected,key=key):raise ValueError('Exact GDO context readback differs')
    for a in payload['assets']:
        expected={'asset_id':a['asset_id'],'source_id':SOURCE_ID,'original_filename':Path(a['path']).name,'source_url':a['source_url'],
            'detected_format':Path(a['path']).suffix.lstrip('.'),'sha256':a['sha256'],'bronze_path':a['path'],
            'metadata':{**a['metadata'],'boundary_sha256':payload['boundary_sha256'],'artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}
        if a['asset_id']not in docs or any(docs[a['asset_id']][k]!=v for k,v in expected.items()):raise ValueError('Exact GDO document readback differs')
    return {'context_rows_exactly_compared':len(rows),'documents_verified':len(docs)}


def _run(year,output,*,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    year=validate_year(year);folder=Path(output).resolve()
    if folder==NAMESPACE or not folder.is_relative_to(NAMESPACE):raise ValueError('Use named gdo-refresh-runs output')
    if (allow_download or load_dwh) and not apply:raise ValueError('Explicit apply required')
    proofs=[Path(__file__),PROJECT/'scripts/build_gdo_spi_basin.py',PROJECT/'scripts/ingest_basin_continuation.py',PROJECT/'scripts/ingest_basin_geoai_context.py',PROJECT/'scripts/ingest_water_energy_context.py',PROJECT/'AI-For-Energy-parser/src/orchestration/kazhydromet_hydro_refresh.py',
        PROJECT/'data/assessment_context/ili-balkhash-full-scope.json',PROJECT/'data/assessment_context/ili_balkhash_connected_basin.geojson',
        PROJECT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson',ORIGINAL/'gdo-archive-provenance.json']
    from scripts.basin_analysis_scope import load_analysis_scope
    analysis=load_analysis_scope(scope_manifest)
    proofs += [analysis['manifest_path'],analysis['boundary_path'],analysis['zones_path'],PROJECT/'scripts/basin_analysis_scope.py']
    plan={'source':'gdo-era5-spi1-v2.0.0','year':year,'source_url':year_url(year),'scope_id':analysis['scope_id'],
        'proofs':[{'path':p.relative_to(PROJECT).as_posix(),'sha256':digest(p)}for p in proofs]}
    with RunLock(PROJECT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        immutable_json(folder/'request-plan.json',plan)
        if not apply:return {'status':'PLANNED','year':year,'output':str(folder)}
        proof=acquire(folder,year,allow_download)
        publication=ORIGINAL/'gdo-spi1-2024' if year==2024 else folder/'publication'
        if scope_manifest is not None:
            baseline=PROJECT/f'output/basin-coverage/balkhash-alakol-kz-20261118/gdo-spi1-{year}'
            publication=baseline if analysis['scope_id']=='balkhash-alakol-kz-v1' and (baseline/'manifest.json').exists() else folder/'publication'
        if not (publication/'manifest.json').exists():
            if publication.exists():raise ValueError('Incomplete publication retained; use another output version')
            kernel.build(proof,publication.relative_to(PROJECT),year,scope_manifest=scope_manifest)
        manifest=read(publication/'manifest.json')
        check_periods([a['period_start']for a in manifest['artifacts']],year)
        if manifest['sources'][0]['sha256']!=proof['sha256']:raise ValueError('Publication source archive differs')
        payload,verified_files=context_prepare('gdo',folder=publication,scope_manifest=scope_manifest)
        immutable_json(folder/'dwh-context-payload.json',payload)
        result={'status':'SUCCEEDED','year':year,'verified_files':verified_files,'context_rows':len(payload['records']),
                'publication_path':(publication/'manifest.json').relative_to(PROJECT).as_posix(),'publication_sha256':digest(publication/'manifest.json'),
                'destination':'DWH' if load_dwh else 'LOCAL_VERSIONED_PUBLICATION_NOT_DWH'}
        if load_dwh:
            from backend.analytics.service import engine
            from sqlalchemy import text
            db=engine()
            try:
                with db.connect()as c:
                    old=list(c.execute(text("SELECT reference_feature_id,asset_id,metric,metadata FROM fact_basin_geoai_context WHERE scope_id=:scope AND metric LIKE 'gdo_%'"),{'scope':payload['scope_id']}).mappings())
                    reject_period_duplicates(payload['records'],old)
                    before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                first=ingest(payload,db,apply=True);checked=verify_context(payload,db);replay=ingest(payload,db,apply=True)
                with db.connect()as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                if before!=after or replay['inserted_context']!=0:raise ValueError('Fact preservation/replay failed')
                result.update(first_apply=first,replay=replay,readback=checked,observations_before=before,observations_after=after)
            finally:db.dispose()
        receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
        immutable_json(receipt,result);return {**result,'receipt_path':str(receipt)}


def run(year,output,*,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    try:return _run(year,output,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
    except Exception as exc:
        from .basin_profile import redact
        folder=Path(output).resolve()
        if folder!=NAMESPACE and folder.is_relative_to(NAMESPACE) and (folder/'request-plan.json').exists():
            receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
            immutable_json(receipt,{'status':'FAILED','year':year,'message':redact(str(exc)),'error_type':type(exc).__name__})
        raise


def register_command(app):
    import typer
    @app.command('basin-gdo-refresh')
    def command(year:int=typer.Option(...,'--year'),output:Path=typer.Option(...,'--output'),
                apply:bool=typer.Option(False,'--apply'),allow_download:bool=typer.Option(False,'--allow-download'),load_dwh:bool=typer.Option(False,'--load-dwh'),scope_manifest:Path=typer.Option(None,'--scope-manifest')):
        from .basin_profile import redact
        try:result=run(year,output,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','message':redact(str(exc))}));raise typer.Exit(1)from exc
        typer.echo(json.dumps(result))
