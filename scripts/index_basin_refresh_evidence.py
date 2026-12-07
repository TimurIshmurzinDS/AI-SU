"""Index successful real refresh receipts; separately read current DWH counts."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,json,hashlib,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
STORE=ROOT/'AI-For-Energy-parser/storage/orchestration'
OUT=ROOT/'output/basin-coverage/continuation-20261118/parser-refresh-verification.json'
PATTERNS={
    'chirps':'basin-refresh/chirps/*/dwh-ingestion.json',
    'hydro':'hydro-refresh-runs/live-14002-june2024-v2/dwh-attempts/*.json',
    'climate':'climate-refresh-runs/live-4278020-june2024-v3/attempts/*.json',
    'jrc':'jrc-refresh/*/attempts/*.json',
    'esri':'esri-refresh/*/attempts/*.json',
    'gdo':'gdo-refresh-runs/cached-2024-reviewed/attempts/*.json',
    'gfm':'gfm-refresh/*/attempts/*/receipt.json',
    'hls':'water-index-refresh-runs/hls-2024-reviewed/attempts/*.json',
    'landsat':'water-index-refresh-runs/landsat-2024-reviewed/attempts/*.json',
    'modis_et':'modis-refresh-runs/*/attempts/*.json',
    'modis_snow':'modis-refresh-runs/*/attempts/*.json',
}


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=OUT)
    OUT=parser.parse_args().output.resolve()
    OUT.relative_to(ROOT/'output')
    if OUT.exists():raise ValueError('Evidence index already exists; preserve the original checkpoint')
    evidence={}
    for name,pattern in PATTERNS.items():
        successful=[]
        for path in STORE.glob(pattern):
            r=json.loads(path.read_text(encoding='utf8'))
            if r.get('status') not in ('PERSISTED_VERIFIED','APPLIED_VERIFIED','SUCCEEDED'):continue
            if name.startswith('modis_') and r.get('dataset')!=name.split('_')[1]:continue
            checks={k:r[k] for k in ('readback','persisted_readback','persisted_verification','replay_readback','context_rows_exactly_compared','documents_verified') if k in r}
            if not checks:continue
            successful.append({'path':path.relative_to(ROOT).as_posix(),'sha256':sha(path),'status':r['status'],
                'checks':checks,'ingestion':r.get('ingestion',r.get('first_apply')),'replay':r.get('replay'),
                'network_allowed':r.get('network_allowed'), 'network_used':r.get('network_used')})
        if not successful:raise ValueError('No successful persisted evidence for '+name)
        evidence[name]=sorted(successful,key=lambda r:r['path'])
    mapfile=OUT.parent/'live-map-refresh-final/all-zone-pointer-hits.json';mapproof=json.loads(mapfile.read_text(encoding='utf8'))
    if mapproof['status']!='VERIFIED' or len(set(mapproof['verified_ids']))!=193:raise ValueError('Map verification incomplete')
    from sqlalchemy import text
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:
            c.execute(text('SET TRANSACTION READ ONLY'))
            counts={'instrument_observations':c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one(),
                'basin_context':c.execute(text("SELECT count(*) FROM fact_basin_geoai_context WHERE scope_id='ili-balkhash-connected-v1'")).scalar_one(),
                'context_zones':c.execute(text("SELECT count(DISTINCT reference_feature_id) FROM fact_basin_geoai_context WHERE scope_id='ili-balkhash-connected-v1'")).scalar_one(),
                'scope_memberships':c.execute(text("SELECT count(*) FROM bridge_basin_scope_entity WHERE scope_id='ili-balkhash-connected-v1'")).scalar_one()}
    finally:db.dispose()
    if counts['context_zones']!=193:raise ValueError('Incomplete current basin zones')
    catalog=ROOT/'data/assessment_context/water_energy_pipeline_catalog.json'
    result={'status':'RECEIPTS_INDEXED_AND_CURRENT_COUNTS_VERIFIED','generated_at':datetime.now(timezone.utc).isoformat(),
        'scope_id':'ili-balkhash-connected-v1','current_dwh_counts':counts,'refresh_receipts':evidence,
        'map_receipt':{'path':mapfile.relative_to(ROOT).as_posix(),'sha256':sha(mapfile),'verified_zones':193},
        'catalog':{'path':catalog.relative_to(ROOT).as_posix(),'sha256':sha(catalog)},
        'limitations':['Receipt checks are historical real-run evidence, not fresh downloads of every provider.','Hydro and climate include fresh public exports; raster runs exercise verified cached sources.','New-period acquisition is parameterized and tested; a successful cached run does not prove availability of any arbitrary future period.']}
    if OUT.exists():raise ValueError('Evidence index already exists; preserve the original checkpoint')
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'path':str(OUT.relative_to(ROOT)),'refresh_families':len(evidence),**counts}))


if __name__=='__main__':main()
