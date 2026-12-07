"""Full2024 eight-day snow-cover cycle; preserve cloud/lake/missing classes and chronology."""
from pathlib import Path
import sys,json,math,calendar
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import numpy as np,rasterio
from rasterio.warp import reproject,Resampling
from rasterio.transform import from_origin
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import unary_union,transform
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import save,digest,validate_zones,next_request
import scripts.build_basin_modis_et as shared
OUT=ROOT/'output/basin-coverage/geoai-20261117/modis-snow-2024'
RAW=ROOT/'AI-For-Energy-parser/storage/evidence/modis_snow_2024'
COLLECTION='modis-10A2-061';LAYERS=['Maximum_Snow_Extent','Eight_Day_Snow_Cover'];NODATA=65535

def snow_stats(values):
    codes,counts=np.unique(values,return_counts=True);c={int(k):int(v) for k,v in zip(codes,counts)};land=c.get(25,0)+c.get(200,0)
    return dict(grid_pixels=values.size,source_footprint_pixels=values.size-c.get(NODATA,0),observed_land_pixels=land,snow_pixels=c.get(200,0),cloud_pixels=c.get(50,0),lake_pixels=c.get(37,0),lake_ice_pixels=c.get(100,0),snow_fraction_of_observed_land=c.get(200,0)/land if land else None,source_class_counts={str(k):v for k,v in c.items()})

def catalog(basin,year=2024):
    items={};pages=0
    for month in range(1,13):
        endpoint='https://planetarycomputer.microsoft.com/api/stac/v1/search';method='POST'
        body={'collections':[COLLECTION],'bbox':list(basin.bounds),'datetime':f'{year}-{month:02}-01T00:00:00Z/{year}-{month:02}-{calendar.monthrange(year,month)[1]}T23:59:59Z','limit':100}
        while endpoint:
            pages+=1
            if pages>100:raise ValueError('Snow catalog pagination bound')
            data=shared.public_json(method,endpoint,**({'json':body} if method=='POST' else {}))
            for item in data['features']:
                if item['id'].startswith(f'MOD10A2.A{year}') and shape(item['geometry']).intersects(basin):items[item['id']]=item
            link=next((l for l in data.get('links',[]) if l['rel']=='next'),None)
            if link:endpoint,method,body=next_request(link,body)
            else:endpoint=None
    return sorted(items.values(),key=lambda i:i['id']),pages

def main(year=2024,output=None,raw=None,scope_manifest=None):
    global OUT,RAW
    if output is not None:OUT=Path(output).resolve()
    if raw is not None:RAW=Path(raw).resolve()
    shared.RAW=RAW
    scope=shared.analysis_scope(scope_manifest,output)
    boundary=scope['boundary_path'];zones_path=scope['zones_path'];basin=scope['basin'];zones=scope['zones']
    zone_ids=scope['zone_ids']
    OUT.mkdir(parents=True,exist_ok=True);items,pages=catalog(basin,year);save(OUT/'catalog.geojson',dict(type='FeatureCollection',features=items));items,superseded=shared.select_latest_versions(items)
    save(OUT/'version-selection.json',dict(rule='Latest processing timestamp per acquisition/tile',superseded_item_ids=superseded))
    collection=shared.public_json('GET',f'https://planetarycomputer.microsoft.com/api/stac/v1/collections/{COLLECTION}');save(OUT/'collection.json',collection)
    grouped=defaultdict(list)
    for item in items:grouped[item['id'].split('.')[1][1:]].append(item)
    if set(grouped)!={f'{year}{day:03d}' for day in range(1,366,8)}:raise ValueError(f'Expected exact46 MODIS8day starts in{year}, got{len(grouped)}')
    print(json.dumps({'snow_periods':len(grouped),'selected_items':len(items),'catalog_pages':pages}),flush=True)
    project=Transformer.from_crs(4326,6933,always_xy=True).transform;extent=transform(project,basin).bounds
    left=math.floor(extent[0]/500)*500;top=math.ceil(extent[3]/500)*500;width=math.ceil((extent[2]-left)/500);height=math.ceil((top-extent[1])/500);grid=from_origin(left,top,500,500)
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=(height,width),transform=grid,dtype='uint16')
    profile=dict(driver='GTiff',width=width,height=height,count=2,dtype='uint16',crs='EPSG:6933',transform=grid,nodata=NODATA,compress='deflate',tiled=True,blockxsize=512,blockysize=512)
    sources=[];artifacts=[];records=[];periods=[]
    for acquisition,selected in sorted(grouped.items()):
        with ThreadPoolExecutor(max_workers=3) as pool:proofs=list(pool.map(shared.fetch,[(i,l) for i in selected for l in LAYERS]))
        sources.extend(proofs);save(OUT/'source-downloads.json',sources)
        result=np.full((2,height,width),NODATA,dtype='uint16');start=datetime.strptime(acquisition,'%Y%j').date().isoformat()
        for item in selected:
            arrays=[];src_crs=src_grid=None
            for layer in LAYERS:
                with rasterio.open(RAW/f"{item['id']}-{layer}.tif") as src:
                    if src_grid is not None and (src.transform!=src_grid or src.crs!=src_crs):raise ValueError('Snow source bands differ')
                    arrays.append(src.read(1).astype('uint16'));src_crs=src.crs;src_grid=src.transform
            temp=np.full_like(result,NODATA)
            # 255 is valid all-eight-days snow in chronology; never treat it as nodata here.
            reproject(np.stack(arrays),temp,src_transform=src_grid,src_crs=src_crs,src_nodata=None,dst_transform=grid,dst_crs='EPSG:6933',dst_nodata=NODATA,resampling=Resampling.nearest)
            good=temp[0]!=NODATA;result[:,good]=temp[:,good]
        result[:,labels==0]=NODATA;target=OUT/f'modis-terra-snow-{start}-basin-500m.tif'
        with rasterio.open(target,'w',**profile) as dst:
            dst.write(result)
            for i,name in enumerate(LAYERS,1):dst.set_band_description(i,name)
            dst.update_tags(source_collection=COLLECTION,period_start=start,interpretation='8day maximum extent, not mean daily cover or snow-water equivalent',chronology='Original8bit snow occurrence flags retained including255',outside_basin_nodata='65535')
        artifacts.append(dict(path=str(target.relative_to(ROOT)),sha256=digest(target),bytes=target.stat().st_size,period_start=start))
        periods.append(dict(period_start=start,source_start=min(i['properties'].get('start_datetime','') for i in selected),source_end=max(i['properties'].get('end_datetime','') for i in selected),tiles=len(selected)))
        for index,identifier in [(None,scope['aggregate_id'])]+[(i+1,identifier) for i,identifier in enumerate(zone_ids)]:
            inside=labels>0 if index is None else labels==index
            records.append(dict(period_start=start,zone_id=identifier,**snow_stats(result[0,inside])))
        save(OUT/'zonal-statistics.json',records);print(json.dumps({'period':start,'tiles':len(selected),'snow_fraction_observed_land':records[-(len(zones)+1)]['snow_fraction_of_observed_land']}),flush=True)
    save(OUT/'temporal-coverage.json',periods)
    for p in [OUT/'catalog.geojson',OUT/'collection.json',OUT/'version-selection.json',OUT/'temporal-coverage.json',OUT/'source-downloads.json',OUT/'zonal-statistics.json']:artifacts.append(dict(path=str(p.relative_to(ROOT)),sha256=digest(p),bytes=p.stat().st_size))
    save(OUT/'manifest.json',dict(source_id='modis',dataset=f'MODIS Terra MOD10A2 Collection6.1 eight-day snow{year}',status=f'DOWNLOADED_COMPLETE_{year}_EIGHT_DAY_CYCLE',source_url=f'https://planetarycomputer.microsoft.com/api/stac/v1/collections/{COLLECTION}',boundary_path=str(boundary.relative_to(ROOT)),boundary_sha256=digest(boundary),zones_path=str(zones_path.relative_to(ROOT)),zones_sha256=digest(zones_path),scope_id=scope['scope_id'],zone_count=len(zones),year=year,period_count=len(periods),catalog_complete_pagination=True,catalog_pages=pages,sources=sources,artifacts=artifacts,records=records,resolution_m=500,crs='EPSG:6933',variables=LAYERS,license='NASA Earth science open data; provider attribution retained',limitations=['Maximum observed snow extent within8days, not daily average snow cover or snow water equivalent.','Cloud/night/no-decision/sourcefill classes remain explicit, never interpreted as snow-free.','Snow fraction uses only observed land codes25 and200; lakes/lakeice are separate.','Original daily chronologybit255 remains valid; output outside basin usesuint16nodata65535.','Terra only; no Aqua fusion, interpolation, or arbitrary cloud-free claim.',f'Selected complete{year} annualcycle; no claim of all historical daily snow data.','500m EPSG6933 grid nearest-resamples approximately463m source.']))
    print(json.dumps({'complete':True,'periods':len(periods),'raw_assets':len(sources)}),flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--scope-manifest',type=Path);p.add_argument('--year',type=int);p.add_argument('--output',type=Path);p.add_argument('--raw',type=Path);p.add_argument('--allow-download',action='store_true');a=p.parse_args()
    if a.scope_manifest is not None:
        if not a.output or not a.allow_download:raise ValueError('New scope requires isolated output and explicit allow-download for catalog/missing sources')
        main(a.year or 2024,a.output,a.raw,a.scope_manifest)
    elif a.year is None:
        if a.output or a.raw:raise ValueError('Versioned output requires explicit year')
        main()
    else:
        if not a.allow_download or not a.output or not a.raw or not 2000<=a.year<datetime.now().year:raise ValueError('Explicit download, completed year and versioned output/raw required')
        namespace=ROOT/'AI-For-Energy-parser/storage/orchestration/modis-refresh-runs'
        if not a.output.resolve().is_relative_to(namespace) or not a.raw.resolve().is_relative_to(namespace) or a.output.exists():raise ValueError('New versioned namespace required')
        main(a.year,a.output,a.raw)
