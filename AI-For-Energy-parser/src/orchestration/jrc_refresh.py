"""Versioned monthly JRC v1.5 refresh using the existing native-grid kernel."""
from pathlib import Path
import hashlib,json,sys,uuid
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from scripts import ingest_basin_jrc as kernel
from scripts.verify_basin_jrc import validate_accounting,compare_publication_rows
from .basin_refresh import write_immutable
from .basin_profile import redact
from .full_run import RunLock
SCOPE=kernel.SCOPE
STORE=ROOT/'AI-For-Energy-parser/storage/orchestration/jrc-refresh'


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))


def validate_months(months):
    if not months or len(months)>36 or len(set(months))!=len(months):raise ValueError('Provide 1–36 distinct JRC v1.5 months')
    for month in months:kernel.month_urls(month)
    return sorted(months)


def validate_publication(p,month,ids,boundary_sha,zones_sha,*,scope_id=SCOPE,aggregate_id='ili-balkhash-full-basin'):
    if (p['scope_id']!=scope_id or p['month']!=month or p['boundary_sha256']!=boundary_sha or p['zones_sha256']!=zones_sha):raise ValueError('Publication scope or period mismatch')
    if len(p['records'])!=len(ids)+1 or {r['zone_id'] for r in p['records']}!=ids|{aggregate_id}:raise ValueError('Incomplete or duplicate zone matrix')
    for row in p['records']:
        if row['month']!=month:raise ValueError('Foreign period')
        validate_accounting(row)


def verified_sources(p):
    expected=kernel.month_urls(p['month'])
    if len(p['sources'])!=2 or {s['source_url'] for s in p['sources']}!=set(expected):raise ValueError('Incomplete native source tiles')
    for proof in p['sources']:
        path=kernel.STORE/proof['source_url'].rsplit('/',1)[1]
        if kernel.sha(path)!=proof['sha256'] or path.stat().st_size!=proof['bytes'] or read(path.with_suffix('.source.json'))!=proof:raise ValueError('Source checksum or receipt mismatch')


def expected_rows(p):
    metadata=json.dumps({k:v for k,v in p.items() if k!='records'},sort_keys=True)
    return [dict(scope_id=p['scope_id'],dataset_version='1.5',metadata_json=metadata,**r) for r in p['records']]


def verify_dwh(publications,db):
    from sqlalchemy import text
    count=0
    with db.connect() as c:
        if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
        for p in publications:
            rows=c.execute(text('SELECT * FROM reviewed_basin_jrc_month WHERE scope_id=:scope AND month=:month AND dataset_version=:version'),{'scope':p['scope_id'],'month':p['month'],'version':'1.5'}).mappings().all()
            count+=compare_publication_rows(expected_rows(p),rows,('scope_id','zone_id','month','dataset_version'))
    return {'exact_readback_rows':count,'months':[p['month'] for p in publications]}


def run(months,*,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    if (allow_download or load_dwh) and not apply:raise ValueError('Download and DWH loading require --apply')
    months=validate_months(months)
    from shapely.geometry import shape
    from shapely.ops import unary_union
    scope_id=SCOPE;aggregate_id='ili-balkhash-full-basin'
    if scope_manifest is not None:
        scope_manifest=Path(scope_manifest)
        if not scope_manifest.is_absolute():scope_manifest=ROOT/scope_manifest
        from scripts.basin_analysis_scope import load_analysis_scope
        reviewed=load_analysis_scope(scope_manifest)
        scope_id=reviewed['scope_id'];aggregate_id=reviewed['aggregate_id']
        bp=reviewed['boundary_path'];zp=reviewed['zones_path'];boundary=reviewed['basin']
        scope={'boundary':{'sha256':reviewed['boundary_sha256']}};za={'sha256':kernel.sha(zp)}
        zones=[(str(f['properties']['zone_id']),shape(f['geometry'])) for f in reviewed['zones']];ids={i for i,_ in zones}
        baseline_path=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/jrc/manifest.json'
    else:
        scope=read(ROOT/'data/assessment_context/ili-balkhash-full-scope.json')
        reference=read(ROOT/'data/assessment_context/ili-balkhash-full-reference.json')
        bp=ROOT/scope['boundary']['path'];za=next(a for a in reference['artifacts'] if a['source_name']=='HydroBASINS' and a['level']==7);zp=ROOT/za['path']
        if kernel.sha(bp)!=scope['boundary']['sha256'] or kernel.sha(zp)!=za['sha256'] or reference['boundary_sha256']!=scope['boundary']['sha256']:raise ValueError('Reviewed geometry changed')
        from shapely.geometry import shape
        from shapely.ops import unary_union
        zones=sorted((str(f['properties']['HYBAS_ID']),shape(f['geometry'])) for f in read(zp)['features']);ids={i for i,_ in zones}
        boundary=unary_union([shape(f['geometry']) for f in read(bp)['features']])
        if len(zones)!=193 or len(ids)!=193 or unary_union([g for _,g in zones]).symmetric_difference(boundary).area/boundary.area>1e-10:raise ValueError('Expected whole 193-zone basin')
        baseline_path=ROOT/'data/assessment_context/ili_balkhash_jrc_manifest.json'
    proofpaths=[bp,zp,baseline_path,Path(__file__),Path(kernel.__file__),ROOT/'scripts/verify_basin_jrc.py',ROOT/'AI-For-Energy-parser/src/orchestration/basin_refresh.py']
    plan={'scope_id':scope_id,'months':months,'dataset_version':'1.5','inputs':[{'path':p.relative_to(ROOT).as_posix(),'sha256':kernel.sha(p)} for p in proofpaths],'destination':'DWH' if load_dwh else 'LOCAL_VERSIONED_PUBLICATION'}
    if scope_manifest is not None:plan['scope_manifest']={'path':Path(scope_manifest).resolve().relative_to(ROOT).as_posix(),'sha256':kernel.sha(Path(scope_manifest))}
    version=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()[:20];folder=STORE/version
    with RunLock(ROOT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        write_immutable(folder/'request.json',plan)
        if not apply:return {'status':'PLANNED','output':str(folder),**plan}
        receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex+'.json')
        committed=[]
        try:
            publications=[]
            baseline=read(baseline_path)
            if scope_manifest is not None:
                historical={Path(a['path']).stem:(ROOT/a['path'],a['sha256']) for a in baseline['artifacts'] if Path(a['path']).stem in months}
            else:historical={m:(ROOT/'data/assessment_context/jrc_v15'/(m+'.json'),sha) for m,sha in baseline['monthly_publication_sha256'].items()}
            for month in months:
                target=folder/(month+'.json')
                if target.exists():
                    if kernel.sha(target)!=read(target.with_suffix('.proof.json'))['sha256']:raise ValueError('Versioned publication checksum changed')
                    p=read(target)
                elif month in historical:
                    old,expected_sha=historical[month]
                    if kernel.sha(old)!=expected_sha:raise ValueError('Historical publication changed')
                    p=read(old)
                else:
                    files=[]
                    for url in kernel.month_urls(month):
                        path=kernel.STORE/url.rsplit('/',1)[1];side=path.with_suffix('.source.json')
                        if not allow_download and not(path.exists() and side.exists()):raise ValueError('Missing cached source; --allow-download required')
                        files.append(kernel.download(url))
                    p=kernel.process_month(month,files,zones,boundary,scope['boundary']['sha256'],za['sha256'],scope_id=scope_id,aggregate_id=aggregate_id,cache_dir=folder/'native-labels' if scope_manifest is not None else None)
                validate_publication(p,month,ids,scope['boundary']['sha256'],za['sha256'],scope_id=scope_id,aggregate_id=aggregate_id);verified_sources(p)
                if p.get('method')!=kernel.METHOD:raise ValueError('Unexpected native accounting method')
                write_immutable(target,p);write_immutable(target.with_suffix('.proof.json'),{'sha256':kernel.sha(target),'month':month});publications.append(p)
            result={'status':'VERIFIED_LOCAL','months':months,'records':sum(len(p['records']) for p in publications),'output':str(folder),'source_proofs_verified':True,'active_publications_unchanged':True,'receipt_path':str(receipt)}
            if load_dwh:
                from backend.analytics.service import engine
                db=engine()
                try:
                    for p in publications:kernel.apply_month(p,db);committed.append(p['month'])
                    result['readback']=verify_dwh(publications,db)
                    # Same immutable keys and exact fields must survive a second application.
                    for p in publications:kernel.apply_month(p,db)
                    result['replay_readback']=verify_dwh(publications,db)
                    result['status']='APPLIED_VERIFIED'
                finally:db.dispose()
            write_immutable(receipt,result);return result
        except Exception as exc:
            write_immutable(receipt,{'status':'FAILED','committed_months':committed,'error':redact(str(exc))});raise
