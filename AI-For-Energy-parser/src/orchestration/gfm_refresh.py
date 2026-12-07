"""Bounded versioned GFM monthly acquisition, QA audit and immutable context load."""
from __future__ import annotations
import calendar,hashlib,json,re,subprocess,sys,uuid
from datetime import date,datetime,timezone
from pathlib import Path
from urllib.parse import urlparse,urljoin
from .full_run import RunLock
from .kazhydromet_hydro_refresh import immutable_json,digest
from .basin_profile import redact
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from scripts.build_gfm_basin_context import BANDS
BASE=ROOT/'output/basin-coverage/continuation-20261118/water-sources'
STORAGE=ROOT/'AI-For-Energy-parser/storage/orchestration/gfm-refresh'
STAC='https://stac.eodc.eu/api/v1/search'
ZONE_SHA='e951c887ff7b4aeeb053b375ef99f8b37e163ace375d55059979dd1a695745e1'

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))

def month_period(month,*,today=None):
    today=today or date.today()
    if not re.fullmatch(r'\d{4}-\d{2}',month):raise ValueError('Month must be YYYY-MM')
    first=date.fromisoformat(month+'-01')
    if first>=today.replace(day=1):raise ValueError('Only completed months supported')
    return first.isoformat(),date(first.year,first.month,calendar.monthrange(first.year,first.month)[1]).isoformat()

def select_items(items,basin,period):
    from shapely.geometry import shape
    seen=set();selected=[]
    for item in items:
        if item['id'] in seen:raise ValueError('Duplicate catalog identity')
        seen.add(item['id'])
        if not re.fullmatch(r'[A-Za-z0-9_.-]+',item['id']):raise ValueError('Unsafe catalog identity')
        when=datetime.fromisoformat(item['properties']['datetime'].replace('Z','+00:00'))
        if not period[0]<=when.date().isoformat()<=period[1]:raise ValueError('Catalog item outside requested period')
        if not shape(item['geometry']).intersects(basin):continue
        for band in BANDS:
            parsed=urlparse(item['assets'][band]['href'])
            if parsed.scheme!='https' or parsed.netloc!='data.eodc.eu':raise ValueError('Untrusted raster asset URL')
        selected.append(item)
    return sorted(selected,key=lambda i:i['id'])

def fetch_catalog(query,fetch):
    method,url,body='POST',STAC,query;pages=[];features=[];seen_pages=set();matched=None
    while True:
        if len(pages)>=1000:raise ValueError('STAC pagination limit exceeded')
        if urlparse(url).scheme!='https' or urlparse(url).netloc!='stac.eodc.eu':raise ValueError('Untrusted STAC next link')
        key=json.dumps([method,url,body],sort_keys=True)
        if key in seen_pages:raise ValueError('STAC pagination loop')
        seen_pages.add(key);response=fetch(method,url,body)
        pages.append({'request':{'method':method,'url':url,'json':body},'response':response})
        features.extend(response['features'])
        if 'numberMatched' in response:
            value=response['numberMatched']
            if matched is not None and matched!=value:raise ValueError('Catalog count changed during pagination')
            matched=value
        links=[link for link in response.get('links',[]) if link.get('rel')=='next']
        if not links:break
        if len(links)!=1:raise ValueError('Ambiguous STAC pagination')
        link=links[0];method=link.get('method','GET').upper()
        if method not in ('GET','POST'):raise ValueError('Unsupported STAC method')
        url=urljoin(url,link['href']);body=link.get('body')
        if link.get('merge'):body={**query,**(body or {})}
    if matched is not None and matched!=len(features):raise ValueError('Incomplete catalog count')
    return {'type':'FeatureCollection','features':features,'numberReturned':len(features),'numberMatched':matched,'pagination_exhausted':True},pages

def command(script,args,log):
    result=subprocess.run([sys.executable,str(ROOT/'scripts'/script),*args],cwd=ROOT,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=14400)
    log.write_text(redact(result.stdout+'\n'+result.stderr),encoding='utf8')
    if result.returncode:raise ValueError('GFM stage failed; see '+log.name)


def acquire_native(publication,selectedpath,selected,attempt,*,allow_download):
    """Retry only unpublished partial acquisition; preserve each verified native file."""
    ledgerpath=publication/'source-ledger.json'
    prior=read(ledgerpath) if ledgerpath.exists() else []
    expected={(i['id'],b)for i in selected for b in BANDS}
    def verified(rows):
        result={}
        for source in rows:
            key=(source['item_id'],source['band'])
            if key not in expected or key in result:raise ValueError('Unexpected native ledger identity')
            if 'error'in source:continue
            path=(ROOT/source['path']).resolve()
            if not path.is_relative_to(publication.resolve()) or not path.is_file() or digest(path)!=source['sha256']:
                raise ValueError('Native cache changed')
            result[key]=(source['path'],source['sha256'])
        return result
    before=verified(prior)
    complete=len(prior)==len(expected) and len(before)==len(expected)
    if complete:return False
    if (publication/'manifest.json').exists():raise ValueError('Cannot retry acquisition of an already published manifest')
    if not allow_download:raise ValueError('BLOCKED_CACHE_MISSING: incomplete native acquisition requires --allow-download')
    if ledgerpath.exists():
        # Exact original bytes remain attached to this unique immutable attempt.
        with (attempt/'source-ledger-before-retry.json').open('xb')as archive:archive.write(ledgerpath.read_bytes())
    command('acquire_gfm_basin_month.py',['--catalog',selectedpath.relative_to(ROOT).as_posix(),'--output',publication.relative_to(ROOT).as_posix()],attempt/'acquire.log')
    current=read(ledgerpath);after=verified(current)
    if any(after.get(key)!=proof for key,proof in before.items()):raise ValueError('Previously verified native proof changed during retry')
    if len(current)!=len(expected) or len(after)!=len(expected):raise ValueError('Incomplete native acquisition')
    return True

def verify_sources(manifest):
    for proof in manifest['sources']+manifest['artifacts']:
        path=(ROOT/proof['path']).resolve()
        if not path.is_relative_to(ROOT) or digest(path)!=proof['sha256']:raise ValueError('Changed GFM source/artifact proof')

def exact_readback(payload,engine):
    from sqlalchemy import text,bindparam
    ids=[a['asset_id'] for a in payload['assets']]
    with engine.connect() as c:
        if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
        query=text('SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND asset_id IN :ids').bindparams(bindparam('ids',expanding=True))
        rows=[dict(r) for r in c.execute(query,{'scope':payload['scope_id'],'ids':ids}).mappings()]
        query=text('SELECT * FROM dim_document WHERE asset_id IN :ids').bindparams(bindparam('ids',expanding=True))
        documents={r['asset_id']:dict(r) for r in c.execute(query,{'ids':ids}).mappings()}
    for row in rows+list(documents.values()):
        if isinstance(row.get('metadata'),str):row['metadata']=json.loads(row['metadata'])
    actual={(r['reference_feature_id'],r['asset_id'],r['metric']):r for r in rows}
    if len(actual)!=len(payload['records']):raise ValueError('DWH context count mismatch')
    for expected in payload['records']:
        row=actual[(expected['reference_feature_id'],expected['asset_id'],expected['metric'])]
        if row['boundary_sha256']!=payload['boundary_sha256'] or any(row[k]!=v for k,v in expected.items()):raise ValueError('DWH context exact readback mismatch')
    from scripts.ingest_basin_geoai_context import source_descriptor
    for asset in payload['assets']:
        expected={'asset_id':asset['asset_id'],'source_id':source_descriptor(payload['scope_id'])['source_id'],'original_filename':Path(asset['path']).name,
                  'source_url':asset['source_url'],'detected_format':Path(asset['path']).suffix.lstrip('.'),
                  'sha256':asset['sha256'],'bronze_path':asset['path'],
                  'metadata':{**asset['metadata'],'boundary_sha256':payload['boundary_sha256'],'artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}
        actual=documents.get(asset['asset_id'])
        if actual is None or any(actual[k]!=v for k,v in expected.items()):raise ValueError('DWH document exact readback mismatch')
    return {'status':'PERSISTED_VERIFIED','context_rows_exactly_compared':len(rows),'documents_exactly_compared':len(documents),'read_only':True}

def reject_period_duplicates(payload,engine):
    from sqlalchemy import MetaData,Table,select
    def key(r):
        meta=r['metadata'];return (r['reference_feature_id'],r['metric'],meta['period_start'],meta['period_end'],meta.get('acquisition_datetime'))
    expected={key(r):r['asset_id'] for r in payload['records']}
    if len(expected)!=len(payload['records']):raise ValueError('Duplicate GFM period identities in proposed payload')
    dates=[r['metadata']['period_start'] for r in payload['records']]
    with engine.connect() as c:
        table=Table('fact_basin_geoai_context',MetaData(),autoload_with=c)
        start=table.c.metadata['period_start'].as_string();end=table.c.metadata['period_end'].as_string();when=table.c.metadata['acquisition_datetime'].as_string()
        query=select(table.c.reference_feature_id,table.c.metric,table.c.asset_id,start.label('start'),end.label('end'),when.label('when')).where(table.c.scope_id==payload['scope_id'],table.c.metric.in_({r['metric']for r in payload['records']}),start.between(min(dates),max(dates)))
        for row in c.execute(query).mappings():
            k=(row['reference_feature_id'],row['metric'],row['start'],row['end'],row['when'])
            if k in expected and expected[k]!=row['asset_id']:raise ValueError('Existing GFM same-period context has another asset; explicit revision review required')

def refresh_geometry(scope_manifest=None):
    from scripts.basin_analysis_scope import load_analysis_scope
    path=Path(scope_manifest) if scope_manifest else None
    if path is not None and not path.is_absolute():path=ROOT/path
    return load_analysis_scope(path)


def refresh_month(month,*,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    if (allow_download or load_dwh) and not apply:raise ValueError('Download and DWH load require --apply')
    period=month_period(month)
    analysis=refresh_geometry(scope_manifest);boundary=analysis['boundary_path'];zones=analysis['zones_path'];basin=analysis['basin']
    extra_scope=['--scope-manifest',str(analysis['manifest_path'])] if scope_manifest else []
    files=[boundary,zones,Path(__file__),ROOT/'scripts/acquire_gfm_basin_month.py',ROOT/'scripts/build_gfm_basin_context.py',ROOT/'scripts/verify_gfm_context.py',ROOT/'scripts/ingest_basin_continuation.py',ROOT/'scripts/ingest_basin_geoai_context.py']
    baseline=BASE/'gfm-june2024' if month=='2024-06' else None
    catalogpath0=BASE/'gfm-june2024-catalog.json';selectedpath0=BASE/'gfm-june2024-selected.json'
    if scope_manifest:
        candidate=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/gfm-june2024'
        baseline=candidate if month=='2024-06' and (candidate/'manifest.json').exists() and read(candidate/'manifest.json').get('scope_id')==analysis['scope_id'] else None
        catalogpath0=candidate/'catalog.json';selectedpath0=candidate/'selected.json'
        files.extend([analysis['manifest_path'],ROOT/'scripts/basin_analysis_scope.py'])
    if baseline:files.extend([baseline/'manifest.json',catalogpath0,selectedpath0])
    request={'month':month,'period':list(period),'scope_id':analysis['scope_id'],'inputs':[{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)}for p in files],
             'cache_adoption':baseline.relative_to(ROOT).as_posix() if baseline else None,'context_identity_namespace':'cems-gfm:'+month+':native20-nearest300-qa-v1'}
    version=hashlib.sha256(json.dumps(request,sort_keys=True).encode()).hexdigest()[:20];folder=STORAGE/(month+'-'+version)
    folder.mkdir(parents=True,exist_ok=True);immutable_json(folder/'request.json',request)
    if not apply:return {'status':'PLANNED','month':month,'output':str(folder),'cache_available':bool(baseline or (folder/'publication/manifest.json').exists()),'load_dwh':load_dwh,'network_used':False}
    with RunLock(ROOT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        attempt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex);attempt.mkdir(parents=True)
        result={'status':'STARTED','month':month,'network_used':False,'dwh_applied':False,'request_sha256':digest(folder/'request.json'),'receipt_path':(attempt/'receipt.json').relative_to(ROOT).as_posix()}
        try:
            publication=baseline or folder/'publication'
            if baseline:
                catalog=read(catalogpath0);selected=select_items(catalog['features'],basin,period)
                if catalog['numberMatched']!=len(catalog['features']):raise ValueError('Incomplete cached catalog')
                existing=read(selectedpath0)['features']
                if sorted(existing,key=lambda i:i['id'])!=selected:raise ValueError('Cached spatial selection differs')
                result['acquire']='REUSED_VERIFIED_SNAPSHOT';result['normalize']='REUSED_VERIFIED_SNAPSHOT'
            else:
                catalogpath=folder/'catalog.json'
                if not catalogpath.exists():
                    if not allow_download:raise ValueError('BLOCKED_CACHE_MISSING: catalog download requires --allow-download')
                    import requests
                    def fetch(method,url,body):
                        response=requests.request(method,url,json=body,timeout=(20,120));response.raise_for_status();return response.json()
                    query={'collections':['GFM'],'bbox':list(basin.bounds),'datetime':period[0]+'T00:00:00Z/'+period[1]+'T23:59:59Z','limit':100}
                    catalog,pages=fetch_catalog(query,fetch);immutable_json(folder/'catalog-pages.json',pages);immutable_json(catalogpath,catalog)
                    immutable_json(folder/'catalog-proof.json',{'catalog_sha256':digest(catalogpath),'pages_sha256':digest(folder/'catalog-pages.json')});result['network_used']=True
                catalogproof=read(folder/'catalog-proof.json')
                if catalogproof!={'catalog_sha256':digest(catalogpath),'pages_sha256':digest(folder/'catalog-pages.json')}:raise ValueError('Changed catalog cache proof')
                catalog=read(catalogpath);selected=select_items(catalog['features'],basin,period)
                if not selected:raise ValueError('BLOCKED_NO_SOURCE_ITEMS: no basin acquisitions in requested month')
                selectedpath=folder/'selected.json';immutable_json(selectedpath,{'type':'FeatureCollection','features':selected})
                if acquire_native(publication,selectedpath,selected,attempt,allow_download=allow_download):result['network_used']=True
                if not (publication/'manifest.json').exists():
                    command('build_gfm_basin_context.py',['--catalog',selectedpath.relative_to(ROOT).as_posix(),'--output',publication.relative_to(ROOT).as_posix(),'--period-start',period[0],'--period-end',period[1],'--identity-namespace',request['context_identity_namespace']]+extra_scope,attempt/'normalize.log')
            manifest=read(publication/'manifest.json')
            if (manifest['period_start'],manifest['period_end'])!=period or manifest['boundary_sha256']!=digest(boundary) or manifest['zones_sha256']!=digest(zones):raise ValueError('Published period/scope mismatch')
            if len(manifest['sources'])!=len(selected)*len(BANDS) or {(s['item_id'],s['band'])for s in manifest['sources']}!={(i['id'],b)for i in selected for b in BANDS}:raise ValueError('Published sources differ from complete spatial catalog')
            items={i['id']:i for i in selected}
            for source in manifest['sources']:
                item=items[source['item_id']]
                if source['source_url']!=item['assets'][source['band']]['href'] or source['datetime']!=item['properties']['datetime']:raise ValueError('Source metadata differs from catalog')
            verify_sources(manifest)
            immutable_json(folder/'publication-proof.json',{'manifest_path':(publication/'manifest.json').relative_to(ROOT).as_posix(),'manifest_sha256':digest(publication/'manifest.json'),'catalog_items':len(catalog['features']),'selected_items':len(selected)})
            command('verify_gfm_context.py',['--folder',publication.relative_to(ROOT).as_posix(),'--output',(attempt/'raster-audit.json').relative_to(ROOT).as_posix()]+extra_scope,attempt/'audit.log')
            from scripts.ingest_basin_continuation import prepare
            from scripts.ingest_basin_geoai_context import ingest
            payload,checked=prepare('gfm',folder=publication,scope_manifest=analysis['manifest_path'] if scope_manifest else None)
            immutable_json(folder/'context-payload.json',payload)
            result.update(status='VERIFIED_LOCAL_CONTEXT',verified_files=checked,assets=len(payload['assets']),context_records=len(payload['records']),source_manifest_sha256=digest(publication/'manifest.json'),raster_audit=read(attempt/'raster-audit.json'))
            if load_dwh:
                from backend.analytics.service import engine
                from sqlalchemy import text
                db=engine()
                try:
                    reject_period_duplicates(payload,db)
                    with db.connect() as c:before=c.scalar(text('SELECT count(*) FROM fact_observation'))
                    first=ingest(payload,db,apply=True);result['dwh_applied']=True
                    replay=ingest(payload,db,apply=True)
                    if replay['inserted_context']:raise ValueError('Context replay inserted duplicate rows')
                    with db.connect() as c:after=c.scalar(text('SELECT count(*) FROM fact_observation'))
                    if before!=after:raise ValueError('Observation count changed during context import')
                    result.update(status='APPLIED_VERIFIED',ingestion=first,replay=replay,persisted_readback=exact_readback(payload,db),fact_observation_count_before=before,fact_observation_count_after=after)
                finally:db.dispose()
            immutable_json(attempt/'receipt.json',result);return result
        except Exception as exc:
            result.update(status='FAILED_AFTER_DWH_COMMIT' if result['dwh_applied'] else 'FAILED',error=redact(str(exc)));immutable_json(attempt/'receipt.json',result);raise

def register_command(app):
    import typer
    @app.command('basin-gfm-refresh')
    def command_cli(month:str=typer.Option(...,'--month'),apply:bool=typer.Option(False,'--apply'),allow_download:bool=typer.Option(False,'--allow-download'),load_dwh:bool=typer.Option(False,'--load-dwh'),scope_manifest:Path=typer.Option(None,'--scope-manifest')):
        try:result=refresh_month(month,apply=apply,allow_download=allow_download,load_dwh=load_dwh,scope_manifest=scope_manifest)
        except Exception as exc:typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}));raise typer.Exit(1)from exc
        typer.echo(json.dumps({k:v for k,v in result.items()if k in ('status','month','output','cache_available','network_used','dwh_applied','context_records','receipt_path')}))
