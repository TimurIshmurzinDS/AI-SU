"""Native-band-backed, QA-masked 300m MNDWI context for the full connected basin.

One lowest-cloud scene per source grid tile in June–September 2024. This is a
mixed-date spectral overview, not water classification, water area or gauge data.
"""
import argparse,json,sys,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import RLock
from datetime import datetime,timezone
import numpy as np
import rasterio
from rasterio.warp import reproject,Resampling
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform,unary_union
import requests
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import digest,save,validate_zones,next_request
from scripts.build_basin_additional_rasters import signed_url
BASE=ROOT/'output/basin-coverage/geoai-20261117/water-indices'
STORE=ROOT/'AI-For-Energy-parser/storage/evidence/basin_water_indices_20261117'
COLLECTIONS={'landsat':'landsat-c2-l2','hls':'hls2-s30'}
BANDS={'landsat':['green','swir16','qa_pixel','qa_radsat','qa_aerosol'],'hls':['B03','B11','Fmask']}
GDAL_LOCK=RLock()
QA_DOCS=['https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands','https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-reflectance','https://hls.gsfc.nasa.gov/data-products/','https://github.com/nasa/HLS-Data-Resources/blob/main/r/HLS_Tutorial.Rmd']

def mndwi(dataset,green,swir,qa,radsat=None,aerosol=None):
    green=np.asarray(green);swir=np.asarray(swir);qa=np.asarray(qa)
    if dataset=='landsat':
        g=green.astype('float32')*.0000275-.2;s=swir.astype('float32')*.0000275-.2
        valid=(green>0)&(swir>0)&(qa>=0)&((qa&63)==0)
        for shift in [8,10,12,14]:valid&=((qa>>shift)&3)<2
        valid&=(np.asarray(radsat)>=0)&((np.asarray(radsat)&((1<<2)|(1<<5)|(1<<11)))==0)
        a=np.asarray(aerosol);valid&=((a&1)==0)&((a&2)!=0)&((a&32)==0)&(((a>>6)&3)<2)
    elif dataset=='hls':
        g=green.astype('float32')*.0001;s=swir.astype('float32')*.0001
        valid=(green!=-9999)&(swir!=-9999)&(qa>=0)&(qa!=255)&((qa&31)==0)&(((qa>>6)&3)<2)
    else:raise ValueError('Unsupported dataset')
    valid&=np.isfinite(g)&np.isfinite(s)&(g>=0)&(s>=0)&(g<=1)&(s<=1)&((g+s)>1e-6)
    result=np.full(g.shape,np.nan,dtype='float32');np.divide(g-s,g+s,out=result,where=valid)
    return result,valid

def select_scenes(items,dataset):
    selected={}
    def rank(item):return (float(item['properties'].get('eo:cloud_cover',100)),item['properties']['datetime'],item['id'])
    for item in items:
        if dataset=='landsat':
            if item['properties'].get('platform') not in ('landsat-8','landsat-9'):continue
            key=item['properties'].get('grid:code') or str(item['properties']['landsat:wrs_path'])+'-'+str(item['properties']['landsat:wrs_row'])
        else:key=item['id'].split('.')[2]
        if not all(b in item['assets'] for b in BANDS[dataset]):continue
        if key not in selected or rank(item)<rank(selected[key]):selected[key]=item
    return sorted(selected.values(),key=rank)

def catalog(dataset,basin,folder,*,start='2024-06-01',end='2024-09-30',allow_download=True):
    query={'collections':[COLLECTIONS[dataset]],'bbox':list(basin.bounds),'datetime':start+'T00:00:00Z/'+end+'T23:59:59Z','limit':1000}
    path=folder/'catalog.json'
    if path.exists():
        result=json.loads(path.read_text(encoding='utf8'))
        if result['query']!=query or not result['complete_pagination']:raise ValueError('Cached query mismatch')
        return result['features']
    if not allow_download:raise ValueError('Catalog not cached; download authorization required')
    save(folder/'query.json',query);url='https://planetarycomputer.microsoft.com/api/stac/v1/search';method='POST';body=query
    seen=set();items={}
    for number in range(100):
        signature=json.dumps([url,method,body],sort_keys=True)
        if signature in seen:raise ValueError('Repeated pagination')
        seen.add(signature)
        r=requests.request(method,url,**({'json':body} if method=='POST' else {}),timeout=120);r.raise_for_status();page=r.json();save(folder/'pages'/f'{number:03d}.json',page)
        for item in page['features']:
            if shape(item['geometry']).intersects(basin):items[item['id']]=item
        print(json.dumps({'dataset':dataset,'catalog_page':number,'exact_items':len(items)}),flush=True)
        link=next((l for l in page['links'] if l['rel']=='next'),None)
        if not link:break
        url,method,body=next_request(link,body)
    else:raise ValueError('Pagination limit reached')
    result={'type':'FeatureCollection','features':list(items.values()),'query':query,'complete_pagination':True,'pages':number+1};save(path,result);return result['features']

def download_asset(item,band,dataset,allow_download=True,*,reuse_roots=()):
    url=item['assets'][band]['href'];path=STORE/dataset/item['id']/(band+'.tif');proofpath=path.with_suffix('.source.json')
    if path.exists() and proofpath.exists():
        proof=json.loads(proofpath.read_text(encoding='utf8'))
        if proof['source_url']!=url or proof['item_id']!=item['id'] or proof['band']!=band or proof['bytes']!=path.stat().st_size or digest(path)!=proof['sha256']:raise ValueError('Cached source mismatch')
        return path,proof
    for archive_root in reuse_roots:
        candidate=Path(archive_root)/dataset/item['id']/(band+'.tif')
        sidecar=candidate.with_suffix('.source.json')
        if candidate.exists() and sidecar.exists():
            proof=json.loads(sidecar.read_text(encoding='utf8'))
            if proof['source_url']!=url or proof['item_id']!=item['id'] or proof['band']!=band or proof['bytes']!=candidate.stat().st_size or digest(candidate)!=proof['sha256']:
                raise ValueError('Reusable native source mismatch')
            if (ROOT/proof['path']).resolve()!=candidate.resolve():raise ValueError('Reusable source path mismatch')
            return candidate,proof
    if not allow_download:raise ValueError('Native band not cached; download authorization required')
    path.parent.mkdir(parents=True,exist_ok=True);partial=path.with_suffix('.partial')
    for attempt in range(3):
        try:
            with requests.get(signed_url(url),stream=True,timeout=(30,120)) as r:
                if r.status_code!=200:raise RuntimeError('Asset HTTP '+str(r.status_code))
                count=0
                with partial.open('wb') as f:
                    for block in r.iter_content(1024*1024):
                        count+=len(block)
                        if count>600_000_000:raise ValueError('Unexpected individual band size')
                        f.write(block)
                if r.headers.get('Content-Length') and count!=int(r.headers['Content-Length']):raise ValueError('Incomplete source download')
                with GDAL_LOCK, rasterio.open(partial) as src:
                    if src.count!=1 or not src.crs:raise ValueError('Invalid native raster')
                    native={'crs':str(src.crs),'shape':list(src.shape),'resolution':list(src.res),'nodata':src.nodata,'dtype':src.dtypes[0]}
                proof={'item_id':item['id'],'band':band,'source_url':url,'sha256':digest(partial),'bytes':count,'native':native,'etag':r.headers.get('ETag'),'retrieved_at':datetime.now(timezone.utc).isoformat(),'path':path.relative_to(ROOT).as_posix()}
            partial.replace(path);save(proofpath,proof);return path,proof
        except Exception:
            if attempt==2:raise RuntimeError('Native asset acquisition failed: '+item['id']+'/'+band) from None
            time.sleep(2)

def native_sample(path,dims,grid,is_qa):
    """Read native samples explicitly; no overview selection or QA nodata collision."""
    with GDAL_LOCK, rasterio.open(path) as src:
        native=src.read(1).astype('int32')
        result=np.full(dims,-9999,dtype='int32')
        # Zero is a valid QA bitfield even where provider metadata calls it nodata.
        nodata=-9999 if is_qa else src.nodata
        reproject(native,result,src_transform=src.transform,src_crs=src.crs,src_nodata=nodata,dst_transform=grid,dst_crs='EPSG:6933',dst_nodata=-9999,resampling=Resampling.nearest,num_threads=1)
        return result

def summarize(values,footprint,labels,ids,*,aggregate_id="ili-balkhash-full-basin"):
    records=[]
    for number,identifier in [(None,aggregate_id)]+list(enumerate(ids,1)):
        inside=labels>0 if number is None else labels==number;good=inside&np.isfinite(values);n=int(inside.sum());v=int(good.sum());sample=values[good]
        records.append({'zone_id':identifier,'grid_pixels':n,'source_footprint_pixels':int((inside&footprint).sum()),'source_footprint_fraction':float((inside&footprint).sum()/n) if n else None,'valid_pixels':v,'valid_fraction':v/n if n else None,'mndwi_mean':float(sample.mean(dtype=np.float64)) if v else None,'mndwi_min':float(sample.min()) if v else None,'mndwi_max':float(sample.max()) if v else None})
    return records

def fetch_scene(item,dataset,allow_download=True):
    with ThreadPoolExecutor(3) as pool:
        return list(pool.map(lambda b:download_asset(item,b,dataset,allow_download),BANDS[dataset]))

def run(dataset,*,start='2024-06-01',end='2024-09-30',output=None,allow_download=True,max_scenes=128,scope_manifest=None):
    if scope_manifest is not None and output is None:raise ValueError("New scope requires isolated output")
    folder=Path(output).resolve() if output is not None else BASE/dataset;folder.mkdir(parents=True,exist_ok=True)
    from scripts.basin_analysis_scope import load_analysis_scope
    analysis=load_analysis_scope(scope_manifest) if scope_manifest is not None else None
    if analysis is not None:
        boundary=analysis['boundary_path'];basin=analysis['basin'];zonespath=analysis['zones_path'];zones=analysis['zones']
        profile=analysis['profile'];grid=profile['transform'];dims=(profile['height'],profile['width'])
        project=Transformer.from_crs(4326,6933,always_xy=True).transform
    else:
        boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson';scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))
        if digest(boundary)!=scope['boundary']['sha256']:raise ValueError('Boundary checksum mismatch')
        basin=unary_union([shape(f['geometry']) for f in json.loads(boundary.read_text(encoding='utf8'))['features']]);zonespath=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
        zones=sorted(json.loads(zonespath.read_text(encoding='utf8'))['features'],key=lambda f:str(f['properties']['HYBAS_ID']));validate_zones(zones,basin)
        with rasterio.open(ROOT/'output/geoai-baseline/dem-basin-300m.tif') as src:profile=src.profile.copy();grid=src.transform;dims=src.shape
        project=Transformer.from_crs(4326,6933,always_xy=True).transform
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=dims,transform=grid,dtype='uint16')
    items=catalog(dataset,basin,folder,start=start,end=end,allow_download=allow_download);selected=select_scenes(items,dataset)
    if not selected or len(selected)>max_scenes:raise ValueError('Selected scene count outside bounded request')
    if any(not start<=item['properties']['datetime'][:10]<=end for item in items):raise ValueError('Catalog contains foreign dates')
    save(folder/'selected-scenes.json',selected)
    print(json.dumps({'dataset':dataset,'selected_scenes':len(selected)}),flush=True)
    output=np.full(dims,np.nan,dtype='float32');scene_index=np.zeros(dims,dtype='uint16');footprint=np.zeros(dims,dtype=bool);sources=[];ledger=[]
    prefetch=ThreadPoolExecutor(3)
    pending={i:prefetch.submit(fetch_scene,item,dataset,allow_download) for i,item in enumerate(selected[:3])}
    for number,item in enumerate(selected,1):
        assets=pending.pop(number-1).result()
        ahead=number+2
        if ahead<len(selected):pending[ahead]=prefetch.submit(fetch_scene,selected[ahead],dataset,allow_download)
        arrays=[]
        for (path,proof),band in zip(assets,BANDS[dataset]):
            arrays.append(native_sample(path,dims,grid,band.startswith('qa_') or band=='Fmask'));sources.append(proof)
        index,valid=mndwi(dataset,*arrays);valid&=labels>0
        present=((arrays[0]>0)&(arrays[1]>0)) if dataset=='landsat' else ((arrays[0]!=-9999)&(arrays[1]!=-9999))
        footprint|=present&(labels>0);take=valid&~np.isfinite(output);output[take]=index[take];scene_index[take]=number
        entry={'scene_index':number,'item_id':item['id'],'datetime':item['properties']['datetime'],'cloud_cover':item['properties'].get('eo:cloud_cover'),'qa_valid_grid_pixels':int(valid.sum()),'contributed_grid_pixels':int(take.sum())};ledger.append(entry);save(folder/'scene-ledger.json',ledger)
        print(json.dumps({'dataset':dataset,'processed':number,'total':len(selected),'contributed':entry['contributed_grid_pixels']}),flush=True)
    prefetch.shutdown(wait=True)
    artifacts=[]
    for name,values,dtype,nodata in [('mndwi',np.where(np.isfinite(output),output,-9999),'float32',-9999),('scene-index',scene_index,'uint16',0),('source-footprint',footprint.astype('uint8'),'uint8',0)]:
        path=folder/(name+'-basin-300m.tif');p=profile.copy();p.update(dtype=dtype,nodata=nodata,count=1)
        with rasterio.open(path,'w',**p) as dst:dst.write(values.astype(dtype),1)
        artifacts.append({'path':path.relative_to(ROOT).as_posix(),'sha256':digest(path),'role':name})
    records=summarize(output,footprint,labels,analysis['zone_ids'] if analysis else [str(f['properties']['HYBAS_ID']) for f in zones],aggregate_id=analysis['aggregate_id'] if analysis else 'ili-balkhash-full-basin');save(folder/'zone-statistics.json',records)
    for p in [folder/'zone-statistics.json',folder/'scene-ledger.json',folder/'selected-scenes.json',folder/'catalog.json']:artifacts.append({'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p),'role':p.stem})
    save(folder/'manifest.json',{'status':'ACQUIRED_DERIVED_VERIFIED','dataset':COLLECTIONS[dataset],'dataset_label':'HLS Sentinel-2 MNDWI' if dataset=='hls' else 'Landsat 8/9 MNDWI','source_url':'https://planetarycomputer.microsoft.com/api/stac/v1/collections/'+COLLECTIONS[dataset],'resolution_m':300,'period_start':start,'period_end':end,'boundary_sha256':digest(boundary),'zones_sha256':digest(zonespath),'zone_count':len(zones),'scope_id':analysis['scope_id'] if analysis else 'ili-balkhash-connected-v1','period':[start,end],'catalog_items':len(items),'selected_scenes':len(selected),'selection':'Minimum catalog cloud fraction per WRS path-row or MGRS tile; ties datetime then ID; overlap first QA-valid pixel in sorted scene order','analysis_crs':'EPSG:6933','analysis_resolution_m':300,'source_archive':'Complete native 30m green, SWIR1 and QA band GeoTIFFs','resampling':'Nearest native spectral and QA samples; not a 300m area average','index':'(green_surface_reflectance - swir1_surface_reflectance)/(green_surface_reflectance + swir1_surface_reflectance)','qa_policy':'Reject fill, cloud/dilation/adjacency, shadow, snow, medium/high aerosol, nonphysical reflectance; Landsat also selected-band saturation, terrain occlusion, invalid/interpolated aerosol and medium/high/reserved confidence flags','scale':.0000275 if dataset=='landsat' else .0001,'offset':-.2 if dataset=='landsat' else 0,'qa_documentation':QA_DOCS,'sources':sources,'scene_ledger':ledger,'records':records,'artifacts':artifacts,'limitations':['Spectral context only; no water classification or water-area estimates.','Selected mixed dates are not a time series or contemporaneous basin snapshot.','Quality screening deliberately leaves gaps, especially aerosol-retrieval gaps over water.','Native rasters are archived; 300m nearest samples do not represent all subpixel water.','Coverage does not establish physical or classification accuracy.']})
    print(json.dumps({'dataset':dataset,'completed':True,'source_footprint_fraction':records[0]['source_footprint_fraction'],'valid_fraction':records[0]['valid_fraction']}),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--dataset',choices=['landsat','hls'],required=True)
    parser.add_argument('--scope-manifest');parser.add_argument('--output',type=Path)
    args=parser.parse_args();run(args.dataset,scope_manifest=args.scope_manifest,output=args.output)
