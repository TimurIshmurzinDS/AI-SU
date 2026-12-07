"""Public MODIS Terra annual ET/PET history with annual percentage QC preserved."""
from pathlib import Path
import sys,json,math,time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import requests,numpy as np,rasterio
from rasterio.warp import reproject,Resampling
from rasterio.transform import from_origin
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform,unary_union
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import save,digest,validate_zones,next_request
from scripts.build_basin_additional_rasters import signed_url
OUT=ROOT/'output/basin-coverage/geoai-20261117/modis-annual-et'
RAW=ROOT/'AI-For-Energy-parser/storage/evidence/modis_annual_et'
COLLECTION='modis-16A3GF-061';LAYERS=['ET_500m','PET_500m','ET_QC_500m'];NODATA=-9999.0

def public_json(method,url,**kwargs):
    for attempt in range(3):
        try:
            response=requests.request(method,url,timeout=90,**kwargs);response.raise_for_status();return response.json()
        except requests.RequestException:
            if attempt==2:raise RuntimeError('Public catalog request failed after3 attempts: '+url.split('?')[0]) from None
            time.sleep(attempt+1)

def decode_annual(et,pet,qc):
    # Annual QC is percentage of growing-season days with interpolated LAI/FPAR.
    valid=(et>=0)&(et<=65500)&(pet>=0)&(pet<=65500)&(qc<=100)
    out=np.full((3,*et.shape),NODATA,dtype='float32')
    out[0,valid]=et[valid]*.1;out[1,valid]=pet[valid]*.1;out[2,valid]=qc[valid]
    return out

def select_latest_versions(items):
    grouped={};superseded=[]
    for item in sorted(items,key=lambda f:f['id']):
        key=tuple(item['id'].split('.')[:4])
        if key in grouped:superseded.append(grouped[key]['id'])
        grouped[key]=item
    return list(grouped.values()),superseded

def validate_metadata(item):
    for key in ['ET_500m','PET_500m']:
        band=item['assets'][key]['raster:bands'][0]
        if band.get('scale')!=.1 or band.get('unit')!='kg/m^2/year':raise ValueError('Annual source scale/unit changed')
    if item['assets']['ET_QC_500m']['raster:bands'][0].get('unit')!='Percent':raise ValueError('Annual QC is not percentage')

def catalog(basin,years=range(2000,2026)):
    items=[];pages=0
    # Narrow annual requests avoid the provider's broad-history query timeout.
    for year in years:
        endpoint='https://planetarycomputer.microsoft.com/api/stac/v1/search';method='POST'
        body={'collections':[COLLECTION],'bbox':list(basin.bounds),'datetime':f'{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z','limit':100}
        while endpoint:
            pages+=1
            if pages>100:raise ValueError('Catalog page bound')
            payload=public_json(method,endpoint,**({'json':body} if method=='POST' else {}))
            items.extend(f for f in payload['features'] if f['id'].startswith('MOD16A3GF.') and shape(f['geometry']).intersects(basin))
            link=next((l for l in payload.get('links',[]) if l['rel']=='next'),None)
            if link:endpoint,method,body=next_request(link,body)
            else:endpoint=None
    if len({i['id'] for i in items})!=len(items):raise ValueError('Duplicate catalog identities')
    return sorted(items,key=lambda f:f['id']),pages

def fetch(task):
    for attempt in range(3):
        try:return fetch_once(task)
        except requests.RequestException:
            if attempt==2:raise RuntimeError('Public MODIS transfer failed after3 attempts: '+task[0]['id']+'/'+task[1]) from None
            time.sleep(attempt+1)

def fetch_once(task):
    item,layer=task;url=item['assets'][layer]['href'];path=RAW/f"{item['id']}-{layer}.tif";side=path.with_suffix('.source.json')
    if path.exists() and side.exists():
        proof=json.loads(side.read_text(encoding='utf-8'))
        if proof['source_url']!=url or proof['sha256']!=digest(path) or proof['bytes']!=path.stat().st_size:raise ValueError('Cached asset mismatch')
        return proof
    # Temporary public SAS token is used only for transfer, never stored/logged.
    href=signed_url(url)
    RAW.mkdir(parents=True,exist_ok=True);partial=path.with_suffix('.partial')
    started=time.monotonic();downloaded=0
    with requests.get(href,stream=True,timeout=(30,180)) as response:
        if response.status_code!=200:raise ValueError(f'Asset download failed HTTP{response.status_code}: {item["id"]}/{layer}')
        with partial.open('wb') as f:
            for chunk in response.iter_content(1024*1024):
                downloaded+=len(chunk)
                if downloaded>500_000_000 or time.monotonic()-started>900:raise ValueError('MODIS source exceeds bounded transfer size/time')
                f.write(chunk)
    partial.replace(path)
    with rasterio.open(path) as src:metadata=dict(shape=list(src.shape),crs=str(src.crs),transform=list(src.transform),dtype=src.dtypes[0],nodata=src.nodata)
    proof=dict(item_id=item['id'],layer=layer,source_url=url,local_path=str(path.relative_to(ROOT)),sha256=digest(path),bytes=path.stat().st_size,retrieved_at=datetime.now(timezone.utc).isoformat(),source_datetime=item['properties'].get('datetime'),source_band_metadata=item['assets'][layer].get('raster:bands'),native_metadata=metadata)
    save(side,proof);return proof

def analysis_scope(scope_manifest=None, output=None):
    if scope_manifest is not None:
        legacy = ROOT / 'output/basin-coverage/geoai-20261117'
        if output is None or Path(output).resolve().is_relative_to(legacy) or Path(output).exists():
            raise ValueError('New scope requires a new isolated output publication')
    from scripts.basin_analysis_scope import load_analysis_scope
    return load_analysis_scope(scope_manifest,resolution=500)


def main(years=range(2000,2026),output=None,raw=None,scope_manifest=None):
    global OUT,RAW
    if output is not None:OUT=Path(output).resolve()
    if raw is not None:RAW=Path(raw).resolve()
    years=list(years)
    scope=analysis_scope(scope_manifest,output)
    boundary=scope['boundary_path'];zones_path=scope['zones_path'];basin=scope['basin'];zones=scope['zones']
    zone_ids=scope['zone_ids']
    OUT.mkdir(parents=True,exist_ok=True);items,pages=catalog(basin,years)
    save(OUT/'catalog.geojson',dict(type='FeatureCollection',features=items));print(json.dumps({'catalog_items':len(items),'pages':pages}),flush=True)
    items,superseded=select_latest_versions(items)
    for item in items:validate_metadata(item)
    save(OUT/'selected-items.geojson',dict(type='FeatureCollection',features=items))
    save(OUT/'version-selection.json',dict(rule='Latest processing timestamp in product identifier per platform/acquisition/tile/collection',superseded_item_ids=superseded))
    if not items:raise ValueError('No annual source tiles')
    metadata_url=f'https://planetarycomputer.microsoft.com/api/stac/v1/collections/{COLLECTION}'
    response=requests.get(metadata_url,timeout=90);response.raise_for_status();save(OUT/'collection.json',response.json())
    guide_url='https://modis-land.gsfc.nasa.gov/pdf/MOD16C61UsersGuideV11Mar112021.pdf';response=requests.get(guide_url,timeout=90);response.raise_for_status();(OUT/'MOD16-user-guide.pdf').write_bytes(response.content)
    grouped=defaultdict(list)
    for item in items:grouped[int(item['id'].split('.')[1][1:5])].append(item)
    if set(grouped)!=set(years):raise ValueError('Annual source catalog does not cover exactly requested years')
    project=Transformer.from_crs(4326,6933,always_xy=True).transform;extent=transform(project,basin).bounds
    left=math.floor(extent[0]/500)*500;top=math.ceil(extent[3]/500)*500;width=math.ceil((extent[2]-left)/500);height=math.ceil((top-extent[1])/500);grid=from_origin(left,top,500,500)
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=(height,width),transform=grid,dtype='uint16')
    profile=dict(driver='GTiff',width=width,height=height,count=3,dtype='float32',crs='EPSG:6933',transform=grid,nodata=NODATA,compress='deflate',tiled=True,blockxsize=512,blockysize=512)
    sources=[];artifacts=[];records=[]
    for year,selected in sorted(grouped.items()):
        if len({i['id'].split('.')[2] for i in selected})!=len(selected):raise ValueError('Multiple versions of same annual tile')
        with ThreadPoolExecutor(max_workers=3) as pool:proofs=list(pool.map(fetch,[(i,l) for i in selected for l in LAYERS]))
        sources.extend(proofs);save(OUT/'source-downloads.json',sources)
        result=np.full((3,height,width),NODATA,dtype='float32');source_flags={}
        for item in selected:
            arrays=[];src_crs=src_grid=None
            for layer in LAYERS:
                with rasterio.open(RAW/f"{item['id']}-{layer}.tif") as src:
                    if src_grid is not None and (src.transform!=src_grid or src.crs!=src_crs):raise ValueError('MODIS bands not aligned')
                    arrays.append(src.read(1));src_crs=src.crs;src_grid=src.transform
            flags,counts=np.unique(arrays[0][arrays[0]>65500],return_counts=True)
            for flag,count in zip(flags,counts):source_flags[str(int(flag))]=source_flags.get(str(int(flag)),0)+int(count)
            values=decode_annual(*arrays);temp=np.full_like(result,NODATA)
            reproject(values,temp,src_transform=src_grid,src_crs=src_crs,src_nodata=NODATA,dst_transform=grid,dst_crs='EPSG:6933',dst_nodata=NODATA,resampling=Resampling.nearest)
            good=temp[0]!=NODATA;result[:,good]=temp[:,good]
        result[:,labels==0]=NODATA;target=OUT/f'modis-terra-et-pet-qc-{year}-basin-500m.tif'
        with rasterio.open(target,'w',**profile) as dst:
            dst.write(result)
            for i,name in enumerate(['annual_ET_kg_m2_year','annual_PET_kg_m2_year','interpolated_LAI_FPAR_growing_season_days_percent'],1):dst.set_band_description(i,name)
            dst.update_tags(source_collection=COLLECTION,year=year,quality='Annual QC percentage retained; no arbitrary QC threshold',grid='500m EPSG6933 nearest resampling of native MODIS sinusoidal source')
        artifacts.append(dict(path=str(target.relative_to(ROOT)),sha256=digest(target),bytes=target.stat().st_size,year=year))
        for index,identifier in [(None,scope['aggregate_id'])]+[(i+1,identifier) for i,identifier in enumerate(zone_ids)]:
            inside=labels>0 if index is None else labels==index;good=inside&(result[0]!=NODATA);n=int(inside.sum());valid=int(good.sum())
            records.append(dict(year=year,zone_id=identifier,grid_pixels=n,valid_pixels=valid,valid_fraction=valid/n if n else None,mean_et_kg_m2_year=float(result[0,good].mean(dtype='float64')) if valid else None,mean_pet_kg_m2_year=float(result[1,good].mean(dtype='float64')) if valid else None,mean_interpolated_input_days_percent=float(result[2,good].mean(dtype='float64')) if valid else None))
        save(OUT/'zonal-statistics.json',records)
        print(json.dumps({'year':year,'tiles':len(selected),'valid_fraction':records[-(len(zones)+1)]['valid_fraction'],'source_nonvegetated_or_fill_pixel_counts_full_tiles':source_flags}),flush=True)
    save(OUT/'source-temporal-coverage.json',[dict(year=year,source_start=min(i['properties']['start_datetime'] for i in selected),source_end=max(i['properties']['end_datetime'] for i in selected),tiles=len(selected)) for year,selected in sorted(grouped.items())])
    for p in [OUT/'catalog.geojson',OUT/'selected-items.geojson',OUT/'version-selection.json',OUT/'source-temporal-coverage.json',OUT/'collection.json',OUT/'MOD16-user-guide.pdf',OUT/'source-downloads.json',OUT/'zonal-statistics.json']:artifacts.append(dict(path=str(p.relative_to(ROOT)),sha256=digest(p),bytes=p.stat().st_size))
    save(OUT/'manifest.json',dict(source_id='modis',dataset='MODIS Terra MOD16A3GF Collection6.1 annual ET/PET',status='DOWNLOADED_ANNUAL_BASIN_HISTORY',source_url=metadata_url,provider_guide_url=guide_url,boundary_path=str(boundary.relative_to(ROOT)),boundary_sha256=digest(boundary),zones_path=str(zones_path.relative_to(ROOT)),zones_sha256=digest(zones_path),scope_id=scope['scope_id'],zone_count=len(zones),requested_years=[min(years),max(years)],actual_years=sorted(grouped),catalog_complete_pagination=True,catalog_pages=pages,catalog_sha256=digest(OUT/'catalog.geojson'),source_platform='Terra only; Aqua not merged',license='NASA Earth science data openly available; provider attribution retained',sources=sources,artifacts=artifacts,records=records,resolution_m=500,crs='EPSG:6933',variables=['annual_ET_kg_m2_year','annual_PET_kg_m2_year','interpolated_LAI_FPAR_growing_season_days_percent'],limitations=['Modeled terrestrial evapotranspiration, not direct station observations or open-water lake evaporation.','Water/desert/barren/snow/urban and other unsupported classes have source fill codes; gaps remain explicit and are not zero-filled.','Annual QC is percentage of growing-season days with interpolated LAI/FPAR, not daily MODIS QC bit flags.','No arbitrary QC cutoff imposed; QC provided for downstream filtering.',f'All selected annual Terra items for requested years{min(years)} through{max(years)}; actual catalog years listed. Year2000 begins2000-02-18 and is incomplete; see source-temporal-coverage.json.','500m output resamples native sinusoidal approximately463m source by nearest neighbour; zonal means use valid output-grid pixels.','No annual basin total volume inferred over unsupported pixels.']))
    print(json.dumps({'complete':True,'years':sorted(grouped),'sources':len(sources)}),flush=True)
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--scope-manifest',type=Path);p.add_argument('--year',type=int);p.add_argument('--output',type=Path);p.add_argument('--raw',type=Path);p.add_argument('--allow-download',action='store_true');a=p.parse_args()
    if a.scope_manifest is not None:
        if not a.output or not a.allow_download:raise ValueError('New scope requires isolated output and explicit allow-download for catalog/missing sources')
        main([a.year] if a.year else range(2000,2026),a.output,a.raw,a.scope_manifest)
    elif a.year is None:
        if a.output or a.raw:raise ValueError('Versioned output requires explicit year')
        main()
    else:
        if not a.allow_download or not a.output or not a.raw or not 2000<=a.year<datetime.now().year:raise ValueError('Explicit download, completed year and versioned output/raw required')
        namespace=ROOT/'AI-For-Energy-parser/storage/orchestration/modis-refresh-runs'
        if not a.output.resolve().is_relative_to(namespace) or not a.raw.resolve().is_relative_to(namespace) or a.output.exists():raise ValueError('New versioned namespace required')
        main([a.year],a.output,a.raw)
