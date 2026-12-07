"""Whole connected-basin monthly JRC v1.5 accounting; no-data is never dry land."""
from pathlib import Path
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
import json
import math
import re
import sys
import numpy as np
import requests
import rasterio
from rasterio.features import rasterize
from rasterio.windows import Window,from_bounds,bounds as window_bounds
from shapely.geometry import shape,box,mapping
from shapely.ops import unary_union
from shapely.strtree import STRtree
from pyproj import Geod
from sqlalchemy import text,event

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
STORE=ROOT/'AI-For-Energy-parser/storage/evidence/jrc_v15'
BASE='https://s3.waw4-1.cloudferro.com/swift/v1/global-surface-water/download2024/monthlyhistory/VER1-5'
GUIDE='https://storage.googleapis.com/water-world/downloads_ancillary/DataUsersGuidev2024_v.5.pdf'
SCOPE='ili-balkhash-connected-v1'
METHOD='NATIVE_GRID_PIXEL_CENTRE_L7_LABELS_WGS84_GEODESIC_ROW_AREA_V1'
WATERBODY_METHOD='NATIVE_GRID_PIXEL_CENTRE_INDEPENDENT_HYDROLAKES_WGS84_GEODESIC_ROW_AREA_V1'
BLOCK=1024


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.partial')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8');tmp.replace(path)


def month_urls(month):
    if not re.fullmatch(r'202[234]-(0[1-9]|1[0-2])',month):raise ValueError('JRC v1.5 monthly archive supports 2022-2024 only')
    year,number=month.split('-')
    return [f'{BASE}/{year}/{year}_{number}/monthlyhistory_{tile}_v1_5_{year}_{number}.tif' for tile in ('70E_50N','80E_50N')]


def accumulate_classes(values,labels,row_area,mask,count):
    inside=labels>0
    if np.any(inside & mask & ~np.isin(values,[0,1,2])):raise ValueError('Unknown unmasked JRC water class')
    weights=np.broadcast_to(row_area[:,None],labels.shape)
    def total(selected):
        output=np.bincount(labels[selected],weights=weights[selected],minlength=count+1)
        output[0]=0;return output
    valid=inside & mask & ((values==1)|(values==2))
    grid=total(inside);observed=total(valid)
    return dict(grid=grid,valid=observed,water=total(inside & mask & (values==2)),unknown=grid-observed)


def download(url):
    STORE.mkdir(parents=True,exist_ok=True);path=STORE/url.rsplit('/',1)[1];side=path.with_suffix('.source.json')
    if path.exists() and side.exists():
        proof=json.loads(side.read_text(encoding='utf8'))
        if proof['source_url']==url and sha(path)==proof['sha256']:return path,proof
        raise ValueError('Existing JRC source checksum mismatch')
    partial=path.with_suffix('.tif.partial');h=hashlib.sha256();size=0
    with requests.get(url,stream=True,timeout=(20,90)) as response:
        response.raise_for_status();expected=int(response.headers.get('Content-Length',0))
        if expected>1_000_000_000:raise ValueError('JRC file exceeds bounded download')
        with partial.open('wb') as f:
            for chunk in response.iter_content(1024*1024):
                size+=len(chunk)
                if size>1_000_000_000:raise ValueError('JRC transfer exceeds bound')
                f.write(chunk);h.update(chunk)
        if expected and size!=expected:raise ValueError('Incomplete JRC download')
        proof={'source_url':url,'sha256':h.hexdigest(),'bytes':size,'content_length':expected or None,
            'etag':response.headers.get('ETag'),'last_modified':response.headers.get('Last-Modified')}
    partial.replace(path);save(side,proof)
    print(json.dumps({'stage':'downloaded','file':path.name,'bytes':size}),flush=True)
    return path,proof


def validate_grid(src,tile):
    west=70 if tile=='70E_50N' else 80
    if (src.crs is None or src.crs.to_epsg()!=4326 or src.count!=1 or src.dtypes[0]!='uint8'
        or src.transform.b!=0 or src.transform.d!=0 or src.transform.a<=0 or src.transform.e>=0
        or any(abs(a-b)>1e-6 for a,b in zip(src.bounds,(west,40,west+10,50)))
        or src.width!=40000 or src.height!=40000 or abs(src.transform.a-0.00025)>1e-12
        or abs(src.transform.a+src.transform.e)>1e-12):
        raise ValueError('Unexpected native JRC grid')


def windows(src,boundary):
    overlap=box(*src.bounds).intersection(boundary)
    w=from_bounds(*overlap.bounds,src.transform)
    for y in range(max(0,int(w.row_off)//BLOCK*BLOCK),min(src.height,math.ceil(w.row_off+w.height)),BLOCK):
        for x in range(max(0,int(w.col_off)//BLOCK*BLOCK),min(src.width,math.ceil(w.col_off+w.width)),BLOCK):
            win=Window(x,y,min(BLOCK,src.width-x),min(BLOCK,src.height-y))
            if boundary.intersects(box(*window_bounds(win,src.transform))):yield win


def label_cache(src,tile,geometries,zone_sha,boundary,cache_dir=None):
    directory=Path(cache_dir) if cache_dir is not None else STORE
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/f'zone-labels-{tile}.tif';proof_path=path.with_suffix('.grid.json')
    fingerprint={'zone_sha256':zone_sha,'transform':list(src.transform),'width':src.width,'height':src.height,'method':METHOD}
    if path.exists() and proof_path.exists() and json.loads(proof_path.read_text(encoding='utf8'))==fingerprint:return path
    tree=STRtree(geometries)
    profile=dict(driver='GTiff',width=src.width,height=src.height,count=1,dtype='uint16',
        crs=src.crs,transform=src.transform,nodata=0,tiled=True,blockxsize=512,blockysize=512,
        compress='LZW',BIGTIFF='IF_SAFER',SPARSE_OK='TRUE')
    partial=path.with_suffix('.partial.tif')
    with rasterio.open(partial,'w',**profile) as target:
        for win in windows(src,boundary):
            indices=tree.query(box(*window_bounds(win,src.transform)),predicate='intersects')
            if not len(indices):continue
            data=rasterize([(geometries[int(i)],int(i)+1) for i in sorted(indices)],
                out_shape=(int(win.height),int(win.width)),transform=src.window_transform(win),dtype='uint16',all_touched=False)
            target.write(data,1,window=win)
    partial.replace(path);save(proof_path,fingerprint);return path


def process_month(month,files,zones,boundary,boundary_sha,zone_sha,*,scope_id=SCOPE,aggregate_id='ili-balkhash-full-basin',cache_dir=None):
    if scope_id!=SCOPE and (cache_dir is None or aggregate_id=='ili-balkhash-full-basin'):raise ValueError('New scope needs separate label cache and aggregate identity')
    count=len(zones);total={k:np.zeros(count+1) for k in ('grid','valid','water','unknown')};geod=Geod(ellps='WGS84')
    sources=[];bounds=[];grids=[]
    for path,proof in files:
        tile='70E_50N' if '70E_50N' in path.name else '80E_50N'
        with rasterio.open(path) as src:
            validate_grid(src,tile);bounds.append(box(*src.bounds));grids.append({'tile':tile,'transform':list(src.transform),'shape':[src.height,src.width],'nodata':src.nodata})
            cache=label_cache(src,tile,[g for _,g in zones],zone_sha,boundary,cache_dir)
            row_areas=np.array([abs(geod.polygon_area_perimeter([0,src.transform.a,src.transform.a,0],
                [src.transform.f+y*src.transform.e]*2+[src.transform.f+(y+1)*src.transform.e]*2)[0])/1e6 for y in range(src.height)])
            n=0
            with rasterio.open(cache) as labels:
                for win in windows(src,boundary):
                    zone=labels.read(1,window=win)
                    if not np.any(zone):continue
                    values=src.read(1,window=win);mask=src.read_masks(1,window=win)>0
                    sums=accumulate_classes(values,zone,row_areas[int(win.row_off):int(win.row_off+win.height)],mask,count)
                    for key in total:total[key]+=sums[key]
                    n+=1
            sources.append(proof);print(json.dumps({'stage':'processed_tile','month':month,'tile':tile,'blocks':n}),flush=True)
    if not unary_union(bounds).covers(boundary):raise ValueError('Source tiles do not cover whole basin')
    records=[]
    for i,identifier in [(0,aggregate_id)]+[(i+1,identifier) for i,(identifier,_) in enumerate(zones)]:
        v={k:float(a.sum() if i==0 else a[i]) for k,a in total.items()}
        if v['grid']<=0:raise ValueError('Zone has no grid pixels')
        records.append({'zone_id':identifier,'month':month,'grid_area_km2':v['grid'],
            'observed_area_km2':v['valid'],'no_observation_area_km2':v['unknown'],
            'observed_water_area_km2':v['water'] if v['valid'] else None,
            'observed_dry_area_km2':v['valid']-v['water'] if v['valid'] else None,
            'observed_area_fraction':v['valid']/v['grid']})
    return {'schema_version':'basin-jrc-month/v1','scope_id':scope_id,'dataset':'JRC Global Surface Water Monthly History v1.5',
        'month':month,'boundary_sha256':boundary_sha,'zones_sha256':zone_sha,'sources':sources,'grids':grids,
        'method':METHOD,'boundary_weighting':'PIXEL_CENTRE_NOT_FRACTIONAL','grid_coverage':'FULL_BASIN_ALL_193_L7' if scope_id==SCOPE else f'FULL_MANAGEMENT_BASIN_ALL_{count}_ANALYSIS_ZONES',
        'class_legend':{'0':'NO_OBSERVATIONS','1':'NOT_WATER','2':'WATER_DETECTED'},
        'guide_url':GUIDE,'guide_locator':'page16, Monthly Water History','records':records,
        'limitations':['2022_2024_HISTORY_NOT_CURRENT_2026','NO_OBSERVATIONS_NOT_ZERO_WATER',
            'NO_BOUNDARY_FRACTIONAL_WEIGHTING','OBSERVED_CLASSIFIED_WATER_NOT_TOTAL_STORAGE_OR_FLOW',
            'JRC_COLLECTION2_EXTENSION_NOT_INDEPENDENTLY_VALIDATED_HERE'],'causal_inference_allowed':False}


def apply_month(payload,db):
    from backend.analytics.basin_scope import config
    scope_id=config(payload.get('scope_id',SCOPE)).scope_id
    encoded=json.dumps({k:v for k,v in payload.items() if k!='records'},sort_keys=True)
    with db.begin() as c:
        c.execute(text('''CREATE TABLE IF NOT EXISTS reviewed_basin_jrc_month (
            scope_id TEXT NOT NULL,zone_id TEXT NOT NULL,month TEXT NOT NULL,dataset_version TEXT NOT NULL,
            grid_area_km2 DOUBLE PRECISION NOT NULL,observed_area_km2 DOUBLE PRECISION NOT NULL,
            no_observation_area_km2 DOUBLE PRECISION NOT NULL,observed_water_area_km2 DOUBLE PRECISION,
            observed_dry_area_km2 DOUBLE PRECISION,observed_area_fraction DOUBLE PRECISION NOT NULL,
            metadata_json TEXT NOT NULL,PRIMARY KEY(scope_id,zone_id,month,dataset_version))'''))
        for row in payload['records']:
            values=dict(scope_id=scope_id,dataset_version='1.5',metadata_json=encoded,**row)
            old=c.execute(text('''SELECT * FROM reviewed_basin_jrc_month WHERE scope_id=:scope_id
                AND zone_id=:zone_id AND month=:month AND dataset_version=:dataset_version'''),values).mappings().first()
            if old:
                if dict(old)!=values:raise ValueError('Existing JRC month differs; refusing overwrite')
            else:c.execute(text('INSERT INTO reviewed_basin_jrc_month ('+','.join(values)+') VALUES ('+','.join(':'+k for k in values)+')'),values)


def publish_manifest():
    expected=['2023-06','2023-09']+[f'2024-{m:02d}' for m in range(1,13)]
    publications=[]
    for month in expected:
        path=ROOT/f'data/assessment_context/jrc_v15/{month}.json'
        if path.exists():publications.append((path,json.loads(path.read_text(encoding='utf8'))))
    months=[p['month'] for _,p in publications]
    manifest={'schema_version':'ili-balkhash-jrc-history/v1','scope_id':SCOPE,
        'status':'COMPLETE_REQUESTED_PERIOD' if months==expected else 'PARTIAL_REQUESTED_PERIOD',
        'requested_months':expected,'completed_months':months,'missing_months':sorted(set(expected)-set(months)),
        'dataset':'JRC Global Surface Water Monthly History v1.5','dataset_url':'https://global-surface-water.appspot.com/download',
        'method':METHOD,'boundary_weighting':'PIXEL_CENTRE_NOT_FRACTIONAL','grid_coverage':'FULL_BASIN_ALL_193_L7',
        'sources':[{'month':p['month'],**s} for _,p in publications for s in p['sources']],
        'monthly_publication_sha256':{p['month']:sha(path) for path,p in publications},
        'observations':[r for _,p in publications for r in p['records']],
        'boundary_sha256':publications[0][1]['boundary_sha256'] if publications else None,
        'causal_inference_allowed':False,'limitations':publications[0][1]['limitations'] if publications else []}
    save(ROOT/'data/assessment_context/ili_balkhash_jrc_manifest.json',manifest)
    return manifest


def waterbody_history(months,apply=False,*,scope_manifest=None,output_path=None):
    """Independent source polygon masks; polygon areas must not be summed."""
    if scope_manifest is not None:
        from backend.analytics.basin_scope import load_scope,KAZAKHSTAN_SCOPE
        checked=load_scope(KAZAKHSTAN_SCOPE)
        manifest=json.loads(Path(scope_manifest).read_text(encoding='utf8'))
        if manifest!=checked or output_path is None:raise ValueError('New JRC scope needs reviewed manifest and isolated output')
        scope_id=KAZAKHSTAN_SCOPE;manifest={**manifest,'boundary_sha256':manifest['boundary']['sha256']}
    else:
        scope_id=SCOPE
        manifest=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-reference.json').read_text(encoding='utf8'))
    artifact=next(a for a in manifest['artifacts'] if a['source_name']=='HydroLAKES')
    path=ROOT/artifact['path']
    if sha(path)!=artifact['sha256']:raise ValueError('HydroLAKES731 artifact checksum mismatch')
    features=json.loads(path.read_text(encoding='utf8'))['features']
    if len(features)!=artifact['count'] or len({f['properties']['Hylak_id'] for f in features})!=artifact['count']:raise ValueError('Expected complete unique reference polygons')
    output=[];geod=Geod(ellps='WGS84')
    for month in months:
        files=[download(u) for u in month_urls(month)];opened=[rasterio.open(p) for p,_ in files]
        try:
            rowsizes=[]
            for src,(p,_) in zip(opened,files):
                validate_grid(src,'70E_50N' if '70E' in p.name else '80E_50N')
                rowsizes.append(np.array([abs(geod.polygon_area_perimeter([0,src.transform.a,src.transform.a,0],
                    [src.transform.f+y*src.transform.e]*2+[src.transform.f+(y+1)*src.transform.e]*2)[0])/1e6 for y in range(src.height)]))
            for index,feature in enumerate(features):
                polygon=shape(feature['geometry']);values={k:0. for k in ('grid','valid','water','unknown')}
                if not unary_union([box(*s.bounds) for s in opened]).covers(polygon):raise ValueError('Reference polygon beyond downloaded tiles')
                for src,areas in zip(opened,rowsizes):
                    if not polygon.intersects(box(*src.bounds)):continue
                    for win in windows(src,polygon):
                        labels=rasterize([(polygon,1)],out_shape=(int(win.height),int(win.width)),
                            transform=src.window_transform(win),dtype='uint8',all_touched=False)
                        if not labels.any():continue
                        sums=accumulate_classes(src.read(1,window=win),labels,areas[int(win.row_off):int(win.row_off+win.height)],src.read_masks(1,window=win)>0,1)
                        for key in values:values[key]+=float(sums[key][1])
                geometry_sha=hashlib.sha256(json.dumps(feature['geometry'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
                output.append({'reference_feature_id':'HydroLAKES:'+str(feature['properties']['Hylak_id']),
                    'month':month,'geometry_sha256':geometry_sha,'grid_area_km2':values['grid'],
                    'observed_area_km2':values['valid'],'no_observation_area_km2':values['unknown'],
                    'observed_water_area_km2':values['water'] if values['valid'] else None,
                    'observed_area_fraction':values['valid']/values['grid'] if values['grid'] else None})
                if (index+1)%100==0:print(json.dumps({'stage':'waterbodies','month':month,'complete':index+1}),flush=True)
        finally:
            for src in opened:src.close()
    proof={'schema_version':'basin-jrc-waterbodies/v1','scope_id':scope_id,'months':months,'reference_count':len(features),
        'source_polygon_artifact_sha256':artifact['sha256'],'reference_source_sha256':artifact['source_sha256'],
        'boundary_sha256':manifest['boundary_sha256'],'sources':[{ 'month':month,**json.loads((STORE/u.rsplit('/',1)[1]).with_suffix('.source.json').read_text())} for month in months for u in month_urls(month)],
        'zone_type':'HYDROLAKES_HISTORICAL_REFERENCE_POLYGON','spatial_semantics':'WITHIN_HISTORICAL_REFERENCE_POLYGON_NOT_ENTIRE_CURRENT_WATERBODY' if scope_manifest is None else 'WITHIN_KAZAKHSTAN_MANAGEMENT_CLIPPED_HISTORICAL_REFERENCE_POLYGON_NOT_ENTIRE_CURRENT_WATERBODY',
        'method':WATERBODY_METHOD,'overlap_policy':'INDEPENDENT_MASKS_DO_NOT_SUM_POLYGONS','records':output,'causal_inference_allowed':False}
    if apply:
        from backend.analytics.service import engine
        db=engine()
        with db.begin() as c:
            c.execute(text('''CREATE TABLE IF NOT EXISTS reviewed_basin_jrc_waterbody (
                scope_id TEXT NOT NULL,reference_feature_id TEXT NOT NULL,month TEXT NOT NULL,dataset_version TEXT NOT NULL,
                geometry_sha256 TEXT NOT NULL,grid_area_km2 DOUBLE PRECISION NOT NULL,observed_area_km2 DOUBLE PRECISION NOT NULL,
                no_observation_area_km2 DOUBLE PRECISION NOT NULL,observed_water_area_km2 DOUBLE PRECISION,
                observed_area_fraction DOUBLE PRECISION,metadata_json TEXT NOT NULL,
                PRIMARY KEY(scope_id,reference_feature_id,month,dataset_version))'''))
            metadata=json.dumps({k:v for k,v in proof.items() if k!='records'},sort_keys=True)
            for row in output:
                value=dict(scope_id=scope_id,dataset_version='1.5',metadata_json=metadata,**row)
                old=c.execute(text('''SELECT * FROM reviewed_basin_jrc_waterbody WHERE scope_id=:scope_id
                    AND reference_feature_id=:reference_feature_id AND month=:month AND dataset_version=:dataset_version'''),value).mappings().first()
                if old:
                    if dict(old)!=value:raise ValueError('Existing waterbody series differs; refusing overwrite')
                else:c.execute(text('INSERT INTO reviewed_basin_jrc_waterbody ('+','.join(value)+') VALUES ('+','.join(':'+k for k in value)+')'),value)
        db.dispose()
    save(Path(output_path) if output_path is not None else ROOT/'data/assessment_context/ili_balkhash_jrc_waterbodies.json',proof)
    print(json.dumps({'stage':'waterbodies_complete','records':len(output),'months':months,'applied':apply}),flush=True)
    return proof


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--months',default=','.join(['2023-06','2023-09']+[f'2024-{m:02d}' for m in range(1,13)]));parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    months=args.months.split(',')
    if len(months)>14 or len(set(months))!=len(months):raise ValueError('At most14 distinct months')
    for month in months:month_urls(month)
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))
    bp=ROOT/scope['boundary']['path'];assert sha(bp)==scope['boundary']['sha256']
    boundary=shape(json.loads(bp.read_text(encoding='utf8'))['features'][0]['geometry'])
    zp=ROOT/'output/basin-coverage/hydrobasins-l7-full-connected.geojson';zone_sha=sha(zp)
    features=json.loads(zp.read_text(encoding='utf8'))['features']
    zones=sorted((str(f['properties']['HYBAS_ID']),shape(f['geometry'])) for f in features)
    reference=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-reference.json').read_text())
    expected=next(a['sha256'] for a in reference['artifacts'] if a['source_name']=='HydroBASINS' and a['level']==7)
    if zone_sha!=expected or len(zones)!=193 or unary_union([g for _,g in zones]).symmetric_difference(boundary).area/boundary.area>1e-10:
        raise ValueError('Whole193zone boundary mismatch')
    db=None
    if args.apply:
        from backend.analytics.service import engine
        db=engine()
        @event.listens_for(db,'do_connect')
        def timeout(dialect,record,args,params):params['connect_timeout']=8
    summaries=[]
    for month in months:
        with ThreadPoolExecutor(max_workers=2) as pool:files=list(pool.map(download,month_urls(month)))
        payload=process_month(month,files,zones,boundary,scope['boundary']['sha256'],zone_sha)
        save(ROOT/f'data/assessment_context/jrc_v15/{month}.json',payload)
        if db:apply_month(payload,db)
        publish_manifest()
        summaries.append(payload['records'][0]);save(ROOT/'output/basin-coverage/jrc-progress.json',{'completed':summaries,'requested':months,'applied':args.apply})
        print(json.dumps({'stage':'month_complete','month':month,'zones':len(payload['records']),'basin':payload['records'][0]}),flush=True)
    if db:db.dispose()


if __name__=='__main__':main()
