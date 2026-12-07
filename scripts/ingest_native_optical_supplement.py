"""Verify and optionally insert a tiny native Landsat sample; never replace300m NULL."""
import argparse,json,sys,hashlib
from pathlib import Path
import numpy as np
import rasterio
from pyproj import Transformer
from shapely.geometry import shape,Polygon
from shapely.ops import transform
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest,validate,ingest
from scripts.build_basin_water_indices import mndwi,BANDS,GDAL_LOCK
OUT=ROOT/'output/basin-coverage/continuation-20261118/requirement-gap-audit/optical-native'

def read(p):return json.loads(p.read_text(encoding='utf8'))

def sample_statistics(values,weights,zone_area):
    v=np.asarray(values,dtype='float64');w=np.asarray(weights,dtype='float64')
    if v.shape!=w.shape or not v.size or not np.isfinite(v).all() or not np.isfinite(w).all() or np.any(w<=0) or np.any(abs(v)>1) or not np.isfinite(zone_area) or zone_area<=0 or w.sum()>zone_area:
        raise ValueError('Invalid native sample/weights/zone area')
    return float(np.average(v,weights=w)),float(w.sum()/zone_area)

def check_supplement(payload):
    if len(payload['assets'])!=1 or len(payload['records'])!=2:raise ValueError('Expected one asset/two supplemental metrics')
    if {r['metric'] for r in payload['records']}!={'native_valid_sample_mndwi','native_valid_area_fraction'}:raise ValueError('Not supplemental metrics')
    for r in payload['records']:
        m=r['metadata']
        if r['asset_id']!=payload['assets'][0]['asset_id'] or r['reference_feature_id']!='HydroBASINS:4070212600' or 'supersedes_asset_id' in m or m['native_pixel_count']!=8 or m['period_start']!='2024-09-03' or m['period_end']!='2024-09-03':raise ValueError('Unexpected scope/period/replacement')
    if 'supersedes_asset_id' in payload['assets'][0].get('metadata',{}):raise ValueError('Supplement cannot replace prior asset')

def verify():
    payload=read(OUT/'context-proposal.json');check_supplement(payload);validate(payload,ROOT)
    manifest=read(OUT/'manifest.json');p=manifest['revision_proposals'][0]
    proofs=payload['source_manifests']+p['sources']+[
        {'path':p['artifact_path'],'sha256':p['artifact_sha256']},
        {'path':p['raster_path'],'sha256':p['raster_sha256']}]
    for proof in proofs:
        path=(ROOT/proof['path']).resolve()
        if not path.is_relative_to(ROOT) or digest(path)!=proof['sha256']:raise ValueError('Consumed evidence SHA mismatch')
    zonespath=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    if digest(zonespath)!=manifest['zones_sha256']:raise ValueError('Zone proof mismatch')
    sha=digest(ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson')
    if payload['boundary_sha256']!=sha or read(ROOT/'data/assessment_context/ili-balkhash-full-scope.json')['boundary']['sha256']!=sha:raise ValueError('Boundary proof mismatch')
    if p['item_id']!='LC08_L2SP_151028_20240903_02_T1' or p['dataset']!='landsat' or p['zone_id']!='4070212600':raise ValueError('Unexpected sample identity/date')
    zone=shape(next(f['geometry'] for f in read(zonespath)['features'] if str(f['properties']['HYBAS_ID'])==p['zone_id']))
    zone=transform(Transformer.from_crs(4326,6933,always_xy=True).transform,zone)
    arrays={};grid=crs=None
    with np.load(ROOT/p['artifact_path'],allow_pickle=False) as data:
        rr,cc,values,weights=[data[k] for k in ['row','col','mndwi','overlap_m2']]
        if len(rr)!=8 or len(set(zip(rr,cc)))!=8:raise ValueError('Duplicated or missing source pixels')
        if {s['band'] for s in p['sources']}!=set(BANDS['landsat']):raise ValueError('Incomplete native QA bands')
        for source in p['sources']:
            if source['item_id']!=p['item_id']:raise ValueError('Mixed source scenes')
            with GDAL_LOCK,rasterio.open(ROOT/source['path']) as src:
                if grid is not None and (src.transform!=grid or src.crs!=crs):raise ValueError('Band grid mismatch')
                grid,crs=src.transform,src.crs
                arrays[source['band']]=np.array([src.read(1,window=rasterio.windows.Window(int(c),int(r),1,1))[0,0] for r,c in zip(rr,cc)])
        recalculated,valid=mndwi('landsat',*[arrays[b] for b in BANDS['landsat']])
        if not valid.all() or not np.array_equal(values,recalculated):raise ValueError('Native QA/reflectance mismatch')
        project=Transformer.from_crs(crs,6933,always_xy=True).transform
        checked=[transform(project,Polygon([grid*(c,r),grid*(c+1,r),grid*(c+1,r+1),grid*(c,r+1)])).intersection(zone).area for r,c in zip(rr,cc)]
        if not np.allclose(weights,checked,rtol=1e-10,atol=1e-6):raise ValueError('Intersection weights differ')
        mean,fraction=sample_statistics(values,weights,zone.area)
        with GDAL_LOCK,rasterio.open(ROOT/p['raster_path']) as src:
            if src.crs!=crs or src.res!=(30,30):raise ValueError('Derived raster CRS/resolution differs')
            raster=src.read();mask=raster[0]!=src.nodata
            if int(mask.sum())!=8:raise ValueError('Raster introduces other observations')
            for r,c,v,w in zip(rr,cc,values,weights):
                x,y=grid*(float(c)+.5,float(r)+.5);dr,dc=src.index(x,y)
                if raster[0,dr,dc]!=v or not np.isclose(raster[1,dr,dc],w,rtol=1e-6):raise ValueError('Raster pixel value/weight location differs')
    expected={'native_valid_sample_mndwi':(mean,'dimensionless'),'native_valid_area_fraction':(fraction,'fraction')}
    for row in payload['records']:
        value,unit=expected[row['metric']]
        if row['unit']!=unit or not np.isclose(row['value_numeric'],value,rtol=1e-12):raise ValueError('Proposed statistic differs')
        md=row['metadata']
        if md['item_id']!=p['item_id'] or md['weights_sha256']!=p['artifact_sha256'] or not np.isclose(md['valid_area_m2'],sum(weights)) or not np.isclose(md['valid_area_fraction'],fraction):raise ValueError('Context semantics/proof mismatch')
    return payload,{'native_pixels':8,'verified_source_proofs':len(proofs),'valid_area_m2':float(sum(weights)),'valid_area_fraction':fraction,'mndwi':mean,'source_payload_sha256':digest(OUT/'context-proposal.json')}

def verify_existing(payload,db):
    """Read back exact persisted context and document fields without any loader call."""
    from sqlalchemy import MetaData,Table,select,text
    from scripts.ingest_basin_geoai_context import SOURCE_ID
    asset=payload['assets'][0]
    expected=[{**r,'scope_id':payload['scope_id'],'boundary_sha256':payload['boundary_sha256']} for r in payload['records']]
    document_expected={'asset_id':asset['asset_id'],'source_id':SOURCE_ID,
        'original_filename':Path(asset['path']).name,'source_url':asset['source_url'],
        'detected_format':Path(asset['path']).suffix.lstrip('.'),'sha256':asset['sha256'],'bronze_path':asset['path'],
        'metadata':{**asset['metadata'],'boundary_sha256':payload['boundary_sha256'],'artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}
    with db.connect() as c:
        if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
        md=MetaData();context=Table('fact_basin_geoai_context',md,autoload_with=c);document=Table('dim_document',md,autoload_with=c)
        actual=[dict(r) for r in c.execute(select(context).where(context.c.scope_id==payload['scope_id'],context.c.asset_id==asset['asset_id'])).mappings()]
        if sorted(actual,key=lambda r:r['metric'])!=sorted(expected,key=lambda r:r['metric']):raise ValueError('Context readback differs or supplemental rows are absent')
        actual_document=c.execute(select(document).where(document.c.asset_id==asset['asset_id'])).mappings().one_or_none()
        if actual_document is None or any(actual_document[k]!=v for k,v in document_expected.items()):raise ValueError('Document readback differs or is absent')
    return {'context_rows_exactly_compared':len(actual),'document_fields_exactly_compared':sorted(document_expected),'read_only':True}


def main():
    parser=argparse.ArgumentParser();mode=parser.add_mutually_exclusive_group();mode.add_argument('--apply',action='store_true');mode.add_argument('--verify-only',action='store_true');args=parser.parse_args()
    payload,result=verify();result.update(status='VERIFIED_READY',applied=False)
    from backend.analytics.service import engine
    from sqlalchemy import text
    db=engine()
    try:
        if args.verify_only:
            result.update(verify_existing(payload,db),status='PERSISTED_VERIFIED')
            (OUT/'supplement-readback.json').write_text(json.dumps(result,indent=2),encoding='utf8')
            print(json.dumps(result));return
        with db.connect() as c:
            before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
            old=[dict(r) for r in c.execute(text("SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND reference_feature_id='HydroBASINS:4070212600' AND metric IN ('mndwi_mean','mndwi_valid_fraction') ORDER BY asset_id,metric"),{'scope':payload['scope_id']}).mappings()]
        first=ingest(payload,db,apply=args.apply)
        result.update(validation=first)
        if args.apply:
            replay=ingest(payload,db,apply=True)
            with db.connect() as c:
                after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
                prior=[dict(r) for r in c.execute(text("SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND reference_feature_id='HydroBASINS:4070212600' AND metric IN ('mndwi_mean','mndwi_valid_fraction') ORDER BY asset_id,metric"),{'scope':payload['scope_id']}).mappings()]
                actual=[dict(r) for r in c.execute(text('SELECT * FROM fact_basin_geoai_context WHERE scope_id=:scope AND asset_id=:asset'),{'scope':payload['scope_id'],'asset':payload['assets'][0]['asset_id']}).mappings()]
                expected=[{**r,'scope_id':payload['scope_id'],'boundary_sha256':payload['boundary_sha256']} for r in payload['records']]
                if sorted(actual,key=lambda r:r['metric'])!=sorted(expected,key=lambda r:r['metric']) or old!=prior or before!=after or replay['inserted_context']:raise ValueError('Readback, legacy preservation or replay failed')
                document=c.execute(text('SELECT sha256,source_url FROM dim_document WHERE asset_id=:asset'),{'asset':payload['assets'][0]['asset_id']}).mappings().one()
                if document['sha256']!=payload['assets'][0]['sha256'] or document['source_url']!=payload['assets'][0]['source_url']:raise ValueError('Document readback differs')
            result.update(status='APPLIED_VERIFIED',applied=True,replay=replay,context_rows_exactly_compared=2,original_grid_context_rows_unchanged=len(old),fact_observation_count_before=before,fact_observation_count_after=after)
        (OUT/('supplement-ingestion.json' if args.apply else 'supplement-dry-run.json')).write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))
    finally:db.dispose()

if __name__=='__main__':main()
