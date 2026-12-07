"""Recompute native JRC classifications for the Kazakhstan management scope."""
import argparse,json,sys
from pathlib import Path
from sqlalchemy import text
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import ingest_basin_jrc as kernel
from scripts.verify_basin_jrc import validate_accounting,compare_publication_rows
from scripts.basin_analysis_scope import load_analysis_scope
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118/jrc'
MANIFEST=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json'
MONTHS=['2023-06','2023-09']+[f'2024-{m:02d}' for m in range(1,13)]

def read(p):return json.loads(Path(p).read_text(encoding='utf8'))
def save(p,data):
    raw=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
    if p.exists():
        if p.read_text(encoding='utf8')!=raw:raise ValueError('Immutable JRC publication differs')
    else:p.parent.mkdir(parents=True,exist_ok=True);p.write_text(raw,encoding='utf8')

def validate_month(data,scope):
    ids=set(scope['zone_ids'])|{scope['aggregate_id']}
    if data['scope_id']!=scope['scope_id'] or data['boundary_sha256']!=scope['boundary_sha256'] or data['zones_sha256']!=kernel.sha(scope['zones_path']):raise ValueError('JRC scope proof differs')
    if len(data['records'])!=len(ids) or {r['zone_id'] for r in data['records']}!=ids:raise ValueError('Incomplete JRC analysis-zone matrix')
    for r in data['records']:
        if r['month']!=data['month']:raise ValueError('Foreign JRC period')
        validate_accounting(r)
    if len(data['sources'])!=2 or {s['source_url'] for s in data['sources']}!=set(kernel.month_urls(data['month'])):
        raise ValueError('Incomplete or foreign native JRC source proofs')
    for s in data['sources']:
        p=kernel.STORE/s['source_url'].rsplit('/',1)[1]
        if kernel.sha(p)!=s['sha256'] or p.stat().st_size!=s['bytes'] or read(p.with_suffix('.source.json'))!=s:raise ValueError('Native JRC source changed')

def expected(data):
    meta=json.dumps({k:v for k,v in data.items() if k!='records'},sort_keys=True)
    return [dict(scope_id=data['scope_id'],dataset_version='1.5',metadata_json=meta,**r) for r in data['records']]

def apply_waterbodies(data,db):
    with db.begin() as c:
        for row in expected(data):
            old=c.execute(text('SELECT * FROM reviewed_basin_jrc_waterbody WHERE scope_id=:scope_id AND reference_feature_id=:reference_feature_id AND month=:month AND dataset_version=:dataset_version'),row).mappings().first()
            if old:
                if dict(old)!=row:raise ValueError('Immutable JRC waterbody differs')
            else:c.execute(text('INSERT INTO reviewed_basin_jrc_waterbody ('+','.join(row)+') VALUES ('+','.join(':'+k for k in row)+')'),row)

def verify(publications,waterbody,db):
    result={}
    with db.connect() as c:
        if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
        for table,docs,keys in [('reviewed_basin_jrc_month',publications,('scope_id','zone_id','month','dataset_version')),
                ('reviewed_basin_jrc_waterbody',[waterbody],('scope_id','reference_feature_id','month','dataset_version'))]:
            planned=[r for d in docs for r in expected(d)]
            actual=c.execute(text('SELECT * FROM '+table+' WHERE scope_id=:scope'),{'scope':waterbody['scope_id']}).mappings().all()
            result[table]=compare_publication_rows(planned,actual,keys)
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--process',action='store_true');p.add_argument('--apply',action='store_true');p.add_argument('--verify-only',action='store_true');a=p.parse_args()
    scope=load_analysis_scope(MANIFEST);OUT.mkdir(parents=True,exist_ok=True)
    plan={'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'zones_sha256':kernel.sha(scope['zones_path']),
        'requested_months':MONTHS,'waterbody_months':['2023-06','2023-09'],'analysis_zones':scope['zone_count'],'native_sources_reused':True,
        'kernel_sha256':kernel.sha(Path(kernel.__file__)),'scope_manifest_sha256':kernel.sha(MANIFEST)}
    save(OUT/'request.json',plan)
    if not (a.process or a.apply or a.verify_only):print(json.dumps({'status':'PLANNED',**plan}));return
    from shapely.geometry import shape
    zones=[(str(f['properties']['zone_id']),shape(f['geometry'])) for f in scope['zones']]
    publications=[]
    for month in MONTHS:
        target=OUT/(month+'.json')
        if target.exists():data=read(target)
        else:
            if not a.process:raise ValueError('Missing recalculated JRC publication; --process required')
            for url in kernel.month_urls(month):
                path=kernel.STORE/url.rsplit('/',1)[1]
                if not path.exists() or not path.with_suffix('.source.json').exists():raise ValueError('Required native JRC archive is not cached')
            files=[kernel.download(u) for u in kernel.month_urls(month)]
            data=kernel.process_month(month,files,zones,scope['basin'],scope['boundary_sha256'],kernel.sha(scope['zones_path']),
                scope_id=scope['scope_id'],aggregate_id=scope['aggregate_id'],cache_dir=OUT/'native-zone-labels')
            save(target,data)
        validate_month(data,scope);publications.append(data)
    path=OUT/'waterbodies.json'
    if path.exists():waterbody=read(path)
    elif a.process:waterbody=kernel.waterbody_history(['2023-06','2023-09'],scope_manifest=MANIFEST,output_path=path)
    else:raise ValueError('Missing recalculated waterbody publication')
    lakes=next(r for r in read(MANIFEST)['references'] if r['source_name']=='HydroLAKES')
    if kernel.sha(ROOT/lakes['path'])!=lakes['sha256']:raise ValueError('Clipped lake polygon artifact changed')
    lake_features=read(ROOT/lakes['path'])['features']
    ids={'HydroLAKES:'+str(f['properties']['Hylak_id']) for f in lake_features}
    import hashlib
    geometry_hashes={'HydroLAKES:'+str(f['properties']['Hylak_id']):hashlib.sha256(json.dumps(f['geometry'],sort_keys=True,separators=(',',':')).encode()).hexdigest() for f in lake_features}
    if waterbody['scope_id']!=scope['scope_id'] or waterbody['boundary_sha256']!=scope['boundary_sha256'] or waterbody['source_polygon_artifact_sha256']!=lakes['sha256']:raise ValueError('Waterbody scope/proof differs')
    pairs={(r['reference_feature_id'],r['month']) for r in waterbody['records']}
    if len(waterbody['records'])!=2*len(ids) or pairs!={(i,m) for i in ids for m in ['2023-06','2023-09']}:raise ValueError('Incomplete waterbody matrix')
    for r in waterbody['records']:
        validate_accounting(r)
        if r['geometry_sha256']!=geometry_hashes[r['reference_feature_id']]:raise ValueError('Waterbody per-polygon geometry proof differs')
    if len(waterbody['sources'])!=4:raise ValueError('Incomplete waterbody native source proofs')
    for month in ['2023-06','2023-09']:
        proofs=[{k:v for k,v in s.items() if k!='month'} for s in waterbody['sources'] if s['month']==month]
        if proofs!=next(d['sources'] for d in publications if d['month']==month):raise ValueError('Waterbody native source proofs differ from checked monthly originals')
    result={'status':'RECOMPUTED_NATIVE_GRID','scope_id':scope['scope_id'],'monthly_records':sum(len(d['records']) for d in publications),
        'waterbody_records':len(waterbody['records']),'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':kernel.sha(p)} for p in [*[OUT/(m+'.json') for m in MONTHS],path]],
        'method':kernel.METHOD,'boundary_weighting':'PIXEL_CENTRE_NOT_FRACTIONAL','old_scope_publications_unchanged':True}
    save(OUT/'manifest.json',result)
    if a.apply or a.verify_only:
        from backend.analytics.service import engine
        db=engine()
        try:
            if a.apply:
                for data in publications:kernel.apply_month(data,db)
                apply_waterbodies(waterbody,db)
            result={**result,'status':'EXACT_PERSISTED_VERIFIED','readback':verify(publications,waterbody,db)}
            if a.apply:
                for data in publications:kernel.apply_month(data,db)
                apply_waterbodies(waterbody,db)
                result['replay_readback']=verify(publications,waterbody,db)
            save(OUT/('ingestion.json' if a.apply else 'verification.json'),result)
        finally:db.dispose()
    print(json.dumps({k:v for k,v in result.items() if k!='artifacts'}))
if __name__=='__main__':main()
