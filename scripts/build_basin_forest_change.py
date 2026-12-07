"""Acquire native Hansen GFC basin data and mapped-pixel statistics, not area estimates."""
from pathlib import Path
import json,sys,math
from datetime import datetime,timezone
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import requests,numpy as np,rasterio
from rasterio.features import rasterize
from rasterio.windows import Window,from_bounds,transform as window_transform,bounds as window_bounds
from shapely.geometry import shape,box,mapping
from shapely.ops import unary_union
from shapely.strtree import STRtree
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import digest,save,validate_zones
OUT=ROOT/'output/basin-coverage/geoai-20261117/forest-change'
RAW=ROOT/'AI-For-Energy-parser/storage/evidence/hansen_gfc_v1_13'
BASE='https://storage.googleapis.com/earthenginepartners-hansen/GFC-2025-v1.13/'
LAYERS=['treecover2000','lossyear','datamask']

def block_counts(labels,cover,loss,mask,n):
    inside=labels>0;valid=inside&(mask>0)&(mask<=2)
    if np.any(valid&((cover>100)|(loss>25))):raise ValueError('Unexpected GFC source values')
    count=lambda chosen:np.bincount(labels[chosen],minlength=n+1).astype('int64')
    return dict(pixels=count(inside),valid=count(valid),land=count(valid&(mask==1)),water=count(valid&(mask==2)),
        canopy_sum=np.bincount(labels[valid],weights=cover[valid],minlength=n+1).astype('int64'),
        loss=np.bincount(labels[valid].astype('int64')*26+loss[valid],minlength=(n+1)*26).reshape(n+1,26).astype('int64'))

def fetch(item):
    tile,layer=item;url=BASE+f'Hansen_GFC-2025-v1.13_{layer}_{tile}.tif';path=RAW/f'{tile}-{layer}.tif';side=path.with_suffix('.source.json')
    if path.exists() and side.exists():
        proof=json.loads(side.read_text(encoding='utf-8'))
        if proof['source_url']!=url or proof['sha256']!=digest(path) or proof['bytes']!=path.stat().st_size:raise ValueError('Cached source differs')
        return proof
    RAW.mkdir(parents=True,exist_ok=True);partial=path.with_suffix('.partial')
    with requests.get(url,stream=True,timeout=(30,180)) as response:
        response.raise_for_status()
        with partial.open('wb') as stream:
            for chunk in response.iter_content(1024*1024):stream.write(chunk)
    partial.replace(path)
    with rasterio.open(path) as src:
        if src.count!=1 or src.dtypes[0]!='uint8' or str(src.crs)!='EPSG:4326':raise ValueError('Unexpected native GFC raster')
        metadata={'shape':list(src.shape),'transform':list(src.transform),'crs':str(src.crs),'nodata':src.nodata}
    proof=dict(tile=tile,layer=layer,source_url=url,local_path=str(path.relative_to(ROOT)),bytes=path.stat().st_size,sha256=digest(path),retrieved_at=datetime.now(timezone.utc).isoformat(),native_metadata=metadata)
    save(side,proof);print(json.dumps({'downloaded':path.name,'bytes':proof['bytes']}),flush=True);return proof

def main():
    boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson';zones_path=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
    if digest(boundary)!=scope['boundary']['sha256']:raise ValueError('Reviewed boundary mismatch')
    basin=unary_union([shape(f['geometry']) for f in json.loads(boundary.read_text(encoding='utf-8'))['features']]);zones=json.loads(zones_path.read_text(encoding='utf-8'))['features'];validate_zones(zones,basin)
    zones.sort(key=lambda f:str(f['properties']['HYBAS_ID']));polygons=[shape(f['geometry']) for f in zones];tree=STRtree(polygons)
    tiles=[]
    for x in range(math.floor(basin.bounds[0]/10)*10,math.ceil(basin.bounds[2]/10)*10,10):
        for y in range(math.ceil(basin.bounds[1]/10)*10,math.ceil(basin.bounds[3]/10)*10+1,10):
            if box(x,y-10,x+10,y).intersects(basin):tiles.append(f'{y:02}N_{x:03}E')
    OUT.mkdir(parents=True,exist_ok=True)
    for name,url in [('provider-download.html',BASE+'download.html'),('provider-catalog.html','https://developers.google.com/earth-engine/datasets/catalog/UMD_hansen_global_forest_change_2025_v1_13')]:
        response=requests.get(url,timeout=90);response.raise_for_status();(OUT/name).write_bytes(response.content)
    with ThreadPoolExecutor(max_workers=3) as pool:sources=list(pool.map(fetch,[(t,l) for t in tiles for l in LAYERS]))
    save(OUT/'source-downloads.json',sources);totals=None;outputs=[]
    for tile in tiles:
        with ExitStack() as stack:
            datasets=[stack.enter_context(rasterio.open(RAW/f'{tile}-{layer}.tif')) for layer in LAYERS];src=datasets[0]
            if any(d.shape!=src.shape or d.transform!=src.transform for d in datasets):raise ValueError('Native source alignment differs')
            intersection=box(*src.bounds).intersection(basin)
            w=from_bounds(*intersection.bounds,transform=src.transform)
            col=max(0,math.floor(w.col_off));row=max(0,math.floor(w.row_off));right=min(src.width,math.ceil(w.col_off+w.width));bottom=min(src.height,math.ceil(w.row_off+w.height))
            clip=Window(col,row,right-col,bottom-row);target=OUT/f'{tile}-basin-native.tif'
            profile=dict(driver='GTiff',width=int(clip.width),height=int(clip.height),count=3,dtype='uint8',crs=src.crs,transform=window_transform(clip,src.transform),nodata=255,compress='deflate',tiled=True,blockxsize=512,blockysize=512,BIGTIFF='YES')
            with rasterio.open(target,'w',**profile) as dst:
                for i,layer in enumerate(LAYERS,1):dst.set_band_description(i,layer)
                dst.update_tags(product='Hansen GFC2025v1.13',scope='Full connected Ili-Balkhash basin',sampling='Native source grid; centre-point basin mask',warning='Mapped pixels are not unbiased area estimates; tree-cover loss is not necessarily deforestation')
                for rr in range(row,bottom,2048):
                    for cc in range(col,right,2048):
                        window=Window(cc,rr,min(2048,right-cc),min(2048,bottom-rr));bounds=box(*window_bounds(window,src.transform));candidates=tree.query(bounds,predicate='intersects')
                        if not len(candidates):continue
                        shape2=(int(window.height),int(window.width));grid=window_transform(window,src.transform)
                        labels=rasterize([(mapping(polygons[i]),int(i)+1) for i in sorted(candidates)],out_shape=shape2,transform=grid,dtype='uint16')
                        if not labels.any():continue
                        data=np.stack([d.read(1,window=window) for d in datasets]);counts=block_counts(labels,*data,len(zones))
                        if totals is None:totals={k:np.zeros_like(v) for k,v in counts.items()}
                        for key,value in counts.items():totals[key]+=value
                        data[:,(labels==0)|(data[2]==0)]=255
                        dst.write(data,window=Window(cc-col,rr-row,window.width,window.height))
                    print(json.dumps({'tile':tile,'native_rows_processed':min(rr+2048,bottom)-row,'total_native_rows':bottom-row}),flush=True)
            outputs.append({'path':str(target.relative_to(ROOT)),'sha256':digest(target),'bytes':target.stat().st_size,'tile':tile})
    records=[]
    for index,identifier in [(None,'ili-balkhash-full-basin')]+[(i+1,str(f['properties']['HYBAS_ID'])) for i,f in enumerate(zones)]:
        values={k:(v.sum(axis=0) if index is None else v[index]) for k,v in totals.items()};valid=int(values['valid']);pixels=int(values['pixels'])
        records.append(dict(zone_id=identifier,native_grid_pixels=pixels,valid_pixels=valid,valid_fraction=valid/pixels if pixels else None,land_pixels=int(values['land']),permanent_water_pixels=int(values['water']),mean_2000_canopy_percent_pixel_weighted=float(values['canopy_sum']/valid) if valid else None,loss_year_pixel_counts={str(2000+y):int(values['loss'][y]) for y in range(1,26)},no_mapped_loss_pixels=int(values['loss'][0])))
    save(OUT/'zonal-statistics.json',records)
    artifacts=outputs+[{'path':str(p.relative_to(ROOT)),'sha256':digest(p),'bytes':p.stat().st_size} for p in [OUT/'zonal-statistics.json',OUT/'source-downloads.json',OUT/'provider-download.html',OUT/'provider-catalog.html']]
    save(OUT/'manifest.json',dict(source_id='gfw',dataset='Hansen Global Forest Change2025v1.13',status='DOWNLOADED_NATIVE_BASIN_DATA',source_url=BASE+'download.html',license='CC-BY-4.0',boundary_path=str(boundary.relative_to(ROOT)),boundary_sha256=digest(boundary),zones_path=str(zones_path.relative_to(ROOT)),zones_sha256=digest(zones_path),zone_count=len(zones),sources=sources,artifacts=artifacts,records=records,variables=LAYERS,loss_years=[2001,2025],canopy_baseline_year=2000,limitations=['Tree canopy cover is vegetation taller than5m; not all vegetation or forest land use.','Loss indicates mapped stand-replacement disturbance, not necessarily deforestation or anthropogenic clearing.','Native-grid counts and canopy means are descriptive map statistics, not unbiased area estimates; no precision area claim.','Algorithms and Landsat inputs change over time; interannual comparisons require caution.','Source native geographic grid retained; raster outside basin and source nodata use255; actual zero remains valid.','No updated tree-cover stock inferred by subtracting loss; gain not acquired.']))
    print(json.dumps({'complete':True,'zones':len(zones),'sources':len(sources),'basin_valid_fraction':records[0]['valid_fraction']}),flush=True)
if __name__=='__main__':main()
