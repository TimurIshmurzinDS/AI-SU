"""Verify existing JRC source hashes and exact DWH rows; no raster recalculation."""
from __future__ import annotations
import argparse,hashlib,json,math,sys
from pathlib import Path
from urllib.parse import urlparse
from sqlalchemy import text,bindparam

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
SCOPE='ili-balkhash-connected-v1'
BASE=ROOT/'data/assessment_context'
STORE=ROOT/'AI-For-Energy-parser/storage/evidence/jrc_v15'
OUT=ROOT/'output/basin-coverage/continuation-20261118/jrc-verification'

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def validate_accounting(row):
    grid,observed,unknown=[row[k] for k in ('grid_area_km2','observed_area_km2','no_observation_area_km2')]
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in (grid,observed,unknown)):raise ValueError('Invalid JRC areas')
    if not math.isclose(grid,observed+unknown,rel_tol=1e-9,abs_tol=1e-8):raise ValueError('Observed plus unknown area does not equal grid area')
    fraction=row['observed_area_fraction']
    if grid==0:
        if fraction is not None:raise ValueError('Zero grid cannot have an observed fraction')
    elif fraction is None or not math.isfinite(fraction) or not math.isclose(fraction,observed/grid,rel_tol=1e-9,abs_tol=1e-10):raise ValueError('Observed fraction differs')
    water=row['observed_water_area_km2'];dry=row.get('observed_dry_area_km2')
    if observed==0:
        if water is not None or dry is not None:raise ValueError('Unobserved area must not become zero water/dry')
    else:
        if water is None or not math.isfinite(water) or water<0 or water>observed+1e-8:raise ValueError('Invalid classified water area')
        if 'observed_dry_area_km2' in row and (dry is None or not math.isfinite(dry) or dry<0 or not math.isclose(water+dry,observed,rel_tol=1e-9,abs_tol=1e-8)):raise ValueError('Dry plus water differs from observed')


def compare_publication_rows(expected,actual,keys):
    def index(rows):
        result={tuple(r[k] for k in keys):dict(r) for r in rows}
        if len(result)!=len(rows):raise ValueError('Duplicate publication identity')
        return result
    a,b=index(expected),index(actual)
    if a!=b:raise ValueError('Exact publication/DWH rows differ (identity, value or metadata)')
    return len(a)


def prepare():
    manifest=read(BASE/'ili_balkhash_jrc_manifest.json');water=read(BASE/'ili_balkhash_jrc_waterbodies.json')
    reference=read(BASE/'ili-balkhash-full-reference.json');proofs={}
    def check(path,expected=None):
        path=Path(path).resolve()
        if not path.is_relative_to(ROOT):raise ValueError('Source path outside project')
        key=path.relative_to(ROOT).as_posix()
        sha=proofs[key]['sha256'] if key in proofs else digest(path)
        if expected is not None and sha!=expected:raise ValueError('JRC evidence checksum differs: '+path.name)
        proofs[key]={'path':key,'sha256':sha,'bytes':path.stat().st_size}
    for name in ['ili_balkhash_jrc_manifest.json','ili_balkhash_jrc_waterbodies.json','ili-balkhash-full-reference.json']:check(BASE/name)
    boundary=manifest['boundary_sha256']
    check(BASE/'ili_balkhash_connected_basin.geojson',boundary)
    if water['boundary_sha256']!=boundary or reference['boundary_sha256']!=boundary:raise ValueError('Boundary bindings differ')
    if manifest['scope_id']!=SCOPE or water['scope_id']!=SCOPE or manifest['status']!='COMPLETE_REQUESTED_PERIOD' or manifest['missing_months']:raise ValueError('JRC scope/publication is incomplete')
    if manifest['completed_months']!=manifest['requested_months']:raise ValueError('Requested/completed months differ')
    zone_artifact=next(a for a in reference['artifacts'] if a['source_name']=='HydroBASINS' and a['level']==7)
    lake_artifact=next(a for a in reference['artifacts'] if a['source_name']=='HydroLAKES')
    for artifact in [zone_artifact,lake_artifact]:check(ROOT/artifact['path'],artifact['sha256'])
    zones={str(f['properties']['HYBAS_ID']) for f in read(ROOT/zone_artifact['path'])['features']}
    lake_features=read(ROOT/lake_artifact['path'])['features']
    lakes={'HydroLAKES:'+str(f['properties']['Hylak_id']):hashlib.sha256(json.dumps(f['geometry'],sort_keys=True,separators=(',',':')).encode()).hexdigest() for f in lake_features}
    if len(zones)!=193 or len(lakes)!=731:raise ValueError('Expected full reference feature counts')
    def sources(items):
        for source in items:
            url=urlparse(source['source_url']);path=STORE/Path(url.path).name
            check(path,source['sha256'])
            side=path.with_suffix('.source.json');check(side)
            stored=read(side)
            if any(stored[k]!=v for k,v in source.items() if k!='month'):raise ValueError('Source sidecar differs')
            if path.stat().st_size!=source['bytes']:raise ValueError('Source byte count differs')
    monthly=[];flattened=[];month_sources=[]
    for month in manifest['completed_months']:
        path=BASE/'jrc_v15'/f'{month}.json';check(path,manifest['monthly_publication_sha256'][month]);p=read(path)
        if p['scope_id']!=SCOPE or p['month']!=month or p['boundary_sha256']!=boundary or p['zones_sha256']!=zone_artifact['sha256']:raise ValueError('Monthly scope/proof differs')
        if {r['zone_id'] for r in p['records']}!=zones|{'ili-balkhash-full-basin'} or len(p['records'])!=194:raise ValueError('Monthly zone coverage differs')
        sources(p['sources']);month_sources.extend({'month':month,**s} for s in p['sources'])
        metadata=json.dumps({k:v for k,v in p.items() if k!='records'},sort_keys=True)
        for row in p['records']:
            if row['month']!=month:raise ValueError('Record month differs')
            validate_accounting(row);monthly.append(dict(scope_id=SCOPE,dataset_version='1.5',metadata_json=metadata,**row));flattened.append(row)
    if flattened!=manifest['observations'] or month_sources!=manifest['sources']:raise ValueError('Monthly and combined publication differ')
    if water['source_polygon_artifact_sha256']!=lake_artifact['sha256'] or water['reference_source_sha256']!=lake_artifact['source_sha256']:raise ValueError('Waterbody source polygon proof differs')
    if water['overlap_policy']!='INDEPENDENT_MASKS_DO_NOT_SUM_POLYGONS':raise ValueError('Wrong polygon aggregation semantics')
    if {(r['reference_feature_id'],r['month']) for r in water['records']}!={(lake,month) for lake in lakes for month in water['months']} or len(water['records'])!=len(lakes)*len(water['months']):raise ValueError('Waterbody/month completeness differs')
    sources(water['sources']);metadata=json.dumps({k:v for k,v in water.items() if k!='records'},sort_keys=True);water_rows=[]
    for row in water['records']:
        if row['geometry_sha256']!=lakes[row['reference_feature_id']]:raise ValueError('Waterbody geometry differs')
        validate_accounting(row);water_rows.append(dict(scope_id=SCOPE,dataset_version='1.5',metadata_json=metadata,**row))
    return monthly,water_rows,list(proofs.values()),manifest['completed_months'],water['months']


def verify_database(connection,monthly,water):
    if connection.dialect.name=='postgresql':connection.execute(text('SET TRANSACTION READ ONLY'))
    result={}
    for table,expected,keys in [('reviewed_basin_jrc_month',monthly,('scope_id','zone_id','month','dataset_version')),('reviewed_basin_jrc_waterbody',water,('scope_id','reference_feature_id','month','dataset_version'))]:
        query=text('SELECT * FROM '+table+' WHERE scope_id=:scope AND dataset_version=:version AND month IN :months').bindparams(bindparam('months',expanding=True))
        rows=connection.execute(query,{'scope':SCOPE,'version':'1.5','months':sorted({r['month'] for r in expected})}).mappings().all()
        result[table+'_exact_rows']=compare_publication_rows(expected,rows,keys)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=OUT/'verification-readback.json');args=parser.parse_args()
    monthly,water,proofs,months,water_months=prepare()
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:result=verify_database(c,monthly,water)
    finally:db.dispose()
    result.update(status='PERSISTED_VERIFIED',applied=False,read_only=True,source_proofs=proofs,months=months,waterbody_months=water_months,
        zones_including_basin=194,waterbody_reference_polygons=731,raster_recalculated=False,
        limitations=['Observed classified surface water is not total storage or discharge.','Unobserved area remains unknown, never dry or zero water.','Independent historical waterbody masks must not be summed.'])
    args.output.parent.mkdir(parents=True,exist_ok=True);temporary=args.output.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');temporary.replace(args.output)
    print(json.dumps({k:v for k,v in result.items() if k!='source_proofs'}))


if __name__=='__main__':main()
