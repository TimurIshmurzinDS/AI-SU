"""Independently verify a tiny GFM native sample; never replace monthly 300m NULL."""
import argparse,json,sys
from pathlib import Path
import numpy as np
import rasterio
from shapely.geometry import shape,Polygon,Point
from shapely.ops import transform
from pyproj import Transformer
from sqlalchemy import text
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest,ingest,validate
from scripts.ingest_native_optical_supplement import verify_existing
from scripts.ingest_chirps_basin_context import immutable_json
from scripts.build_gfm_basin_context import BANDS,screen
OUT=ROOT/'output/basin-coverage/continuation-20261118/gfm-missingness-audit'
ZONE='4070212390'


def statistics(values,weights,zone_area):
    v=np.asarray(values);w=np.asarray(weights,dtype=float)
    if v.shape!=w.shape or not v.size or not np.isin(v,[0,1]).all() or not np.isfinite(w).all() or np.any(w<=0) or not np.isfinite(zone_area) or zone_area<=0 or w.sum()>zone_area:
        raise ValueError('Invalid evaluable sample')
    return float(np.average(v,weights=w)),float(w.sum()/zone_area)


def prepare():
    proposal_path=OUT/'native-supplement-proposal.json'
    proposal=json.loads(proposal_path.read_text(encoding='utf8'))
    audit_path=OUT/'audit.json';audit=json.loads(audit_path.read_text(encoding='utf8'))
    manifest_path=ROOT/'output/basin-coverage/continuation-20261118/water-sources/gfm-june2024/manifest.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf8'))
    zones_path=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    if digest(audit_path)!=proposal['audit_sha256'] or digest(manifest_path)!=audit['input_proof']['manifest_sha256'] or digest(zones_path)!=audit['input_proof']['zones_sha256'] or digest(boundary)!=manifest['boundary_sha256']:
        raise ValueError('Changed source/geometry proof')
    if len(proposal['proposals'])!=1:raise ValueError('Unexpected proposal count')
    p=proposal['proposals'][0]
    if p['zone_id']!=ZONE or p['acquisition_datetime']!='2024-06-18T12:44:06Z' or p['item_id']!='ENSEMBLE_FLOOD_20240618T124406_VV_AS020M_E027N048T3':raise ValueError('Unexpected sample identity')
    cells=p['cells'];pairs=[(r['row'],r['col']) for r in cells]
    if len(cells)!=24 or len(set(pairs))!=24 or {s['band'] for s in p['sources']}!=set(BANDS) or len(p['sources'])!=5:raise ValueError('Incomplete/duplicate pixels or QA bands')
    original={(s['item_id'],s['band']):s for s in manifest['sources']}
    arrays={};grid=crs=None
    for source in p['sources']:
        path=(ROOT/source['path']).resolve()
        if not path.is_relative_to(ROOT) or digest(path)!=source['sha256'] or source!=original.get((p['item_id'],source['band'])):raise ValueError('Native source proof mismatch')
        with rasterio.open(path) as src:
            if grid is not None and (grid!=src.transform or crs!=src.crs):raise ValueError('Native grids differ')
            if src.res!=(20,20):raise ValueError('Unexpected native resolution')
            grid,crs=src.transform,src.crs
            arrays[source['band']]=np.array([src.read(1,window=rasterio.windows.Window(c,r,1,1))[0,0] for r,c in pairs])
    if str(crs)!=p['source_crs'] or list(grid)!=p['source_affine']:raise ValueError('Proposed grid differs')
    for i,cell in enumerate(cells):
        if any(cell['qa_values'][b]!=int(arrays[b][i]) for b in BANDS):raise ValueError('Paired native QA mismatch')
    _,valid,flood,_=screen(*[arrays[b] for b in BANDS])
    if not valid.all() or not np.isin(arrays[BANDS[0]],[0,1]).all():raise ValueError('Invalid source sample')
    geo=shape(next(f['geometry'] for f in json.loads(zones_path.read_text(encoding='utf8'))['features'] if str(f['properties']['HYBAS_ID'])==ZONE))
    zone=transform(Transformer.from_crs(4326,crs,always_xy=True).transform,geo)
    project=Transformer.from_crs(crs,6933,always_xy=True).transform
    weights=[]
    for cell,(r,c),f in zip(cells,pairs,flood):
        if not zone.covers(Point(grid*(c+.5,r+.5))):raise ValueError('Cell centre outside selected zone')
        polygon=Polygon([grid*(c,r),grid*(c+1,r),grid*(c+1,r+1),grid*(c,r+1)])
        area=transform(project,polygon.intersection(zone)).area
        if not np.isclose(area,cell['overlap_area_m2'],rtol=1e-10,atol=1e-6) or int(f)!=cell['flood']:raise ValueError('Exact cell weight/flood differs')
        weights.append(area)
    zone_area=transform(Transformer.from_crs(4326,6933,always_xy=True).transform,geo).area
    mean,fraction=statistics(flood,weights,zone_area)
    for actual,key in [(mean,'flood_fraction_of_valid_overlap'),(fraction,'valid_area_fraction_of_zone'),(sum(weights),'valid_overlap_area_m2'),(zone_area,'zone_area_m2')]:
        if not np.isclose(actual,p[key],rtol=1e-12,atol=1e-10):raise ValueError('Proposed statistic differs')
    proof=[{'path':q.relative_to(ROOT).as_posix(),'sha256':digest(q)} for q in [proposal_path,audit_path,manifest_path,zones_path,boundary]]
    md={'dataset_label':'CEMS GFM native single-acquisition sample','period_start':'2024-06-18','period_end':'2024-06-18',
        'display_on_map':True,'measurement_basis':'NATIVE_VALID_SAMPLE_NOT_WHOLE_ZONE_OR_MONTHLY_FLOOD',
        'acquisition_datetime':p['acquisition_datetime'],'item_id':p['item_id'],'native_pixel_count':24,
        'valid_area_m2':sum(weights),'zone_area_m2':zone_area,'valid_area_fraction':fraction,
        'weighting':'EPSG:6933 area of each native 20m cell intersected with exact zone',
        'qa_rule':'flood in {0,1}, reference=0, exclusion=0, likelihood<=100, advisory=0; no additional confidence threshold',
        'limitations':['Only selected evaluable cell centres, not all intersecting boundary cells or dates.','Zero flood applies only to this valid sample; original 300m NULL remains unchanged.','No discharge or water volume inference.'],
        'source_proofs':proof,'native_sources':p['sources']}
    sha=digest(proposal_path);asset={'asset_id':'asset_'+sha[:32],'path':proposal_path.relative_to(ROOT).as_posix(),'sha256':sha,
        'source_url':'https://extwiki.eodc.eu/GFM','metadata':md}
    records=[{'reference_feature_id':'HydroBASINS:'+ZONE,'asset_id':asset['asset_id'],'metric':metric,'value_numeric':value,'unit':'fraction','metadata':md}
             for metric,value in [('gfm_native_sample_flood_fraction',mean),('gfm_native_valid_area_fraction',fraction)]]
    payload={'scope_id':'ili-balkhash-connected-v1','boundary_sha256':digest(boundary),'assets':[asset],'records':records}
    validate(payload,ROOT)
    return payload,{'native_pixels':24,'source_bands_verified':5,'valid_area_m2':sum(weights),'valid_area_fraction':fraction,'sample_flood_fraction':mean}


def prior(c):
    return [dict(r) for r in c.execute(text("SELECT * FROM fact_basin_geoai_context WHERE reference_feature_id=:zone AND scope_id='ili-balkhash-connected-v1' AND metric LIKE 'gfm_%' AND metric NOT LIKE 'gfm_native_%' ORDER BY asset_id,metric"),{'zone':'HydroBASINS:'+ZONE}).mappings()]


def main():
    parser=argparse.ArgumentParser(description=__doc__);mode=parser.add_mutually_exclusive_group();mode.add_argument('--apply',action='store_true');mode.add_argument('--verify-only',action='store_true');args=parser.parse_args()
    payload,result=prepare();immutable_json(OUT/'context-proposal.json',payload)
    from backend.analytics.service import engine
    db=engine()
    try:
        with db.connect() as c:before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one();old=prior(c)
        if args.verify_only:result.update(verify_existing(payload,db))
        else:result.update(ingest(payload,db,apply=args.apply))
        if args.apply:result.update(verify_existing(payload,db));result['replay']=ingest(payload,db,apply=True)
        with db.connect() as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one();unchanged=prior(c)==old
        if before!=after or not unchanged:raise ValueError('Original observations/context changed')
        result.update(status='VERIFIED' if args.apply or args.verify_only else 'VERIFIED_IMPORT_READY',fact_observation_count_before=before,fact_observation_count_after=after,
                      original_grid_context_rows_unchanged=len(old),payload_sha256=digest(OUT/'context-proposal.json'))
        target=OUT/('supplement-readback.json' if args.verify_only else 'supplement-ingestion.json' if args.apply else 'supplement-dry-run.json')
        if args.apply and target.exists():target=OUT/'supplement-replay.json'
        if args.apply and not target.exists():immutable_json(target,result)
        else:target.write_text(json.dumps(result,indent=2),encoding='utf8')
        print(json.dumps(result))
    finally:db.dispose()


if __name__=='__main__':main()
