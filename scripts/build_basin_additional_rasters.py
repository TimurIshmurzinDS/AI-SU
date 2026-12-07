"""Acquire native public Esri annual/NASADEM tiles and separate basin context grids."""
from pathlib import Path
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import sys
from threading import Lock
from urllib.parse import urlsplit
import time
import numpy as np
import requests
import rasterio
from rasterio.features import rasterize
from rasterio.warp import reproject, Resampling
from pyproj import Transformer
from shapely.geometry import shape, mapping
from shapely.ops import transform, unary_union

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_basin_geoai_rasters import digest, save, validate_zones, summarize, next_request
BASE = ROOT/'output/basin-coverage/geoai-20261117/additional-rasters'
STORE = ROOT/'AI-For-Energy-parser/storage/evidence/additional_basin_rasters'
COLLECTIONS = {'esri':'io-lulc-annual-v02', 'nasadem':'nasadem'}
TOKENS = {}
TOKEN_LOCK = Lock()


def signed_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname.endswith('.blob.core.windows.net') or parsed.query:
        raise ValueError('Expected unsigned Azure catalog asset')
    account, container = parsed.hostname.split('.')[0], parsed.path.strip('/').split('/')[0]
    key = (account,container)
    with TOKEN_LOCK:
        cached = TOKENS.get(key)
        if cached is None or datetime.fromisoformat(cached['msft:expiry'].replace('Z','+00:00')).timestamp() < time.time()+300:
            for attempt in range(4):
                response = requests.get(f'https://planetarycomputer.microsoft.com/api/sas/v1/token/{account}/{container}',timeout=60)
                if response.status_code == 200: break
                if response.status_code not in (429,502,503,504): raise RuntimeError(f'Public token service HTTP {response.status_code}')
                delay = int(response.headers.get('Retry-After',str(2**attempt)))
                if delay > 120: raise RuntimeError('Provider requests a longer retry pause')
                time.sleep(delay)
            else: raise RuntimeError('Public token service temporarily unavailable')
            cached = response.json();TOKENS[key] = cached
        return url+'?'+cached['token']


def select_items(items, basin, dataset, year):
    selected = []
    for item in items:
        geometry = shape(item['geometry'])
        if dataset == 'esri':
            if not item['id'].endswith('-'+str(year)): continue
            # STAC dateline tile polygons are represented as world-spanning rings.
            # Their UTM-zone identity disambiguates them without treating bbox as data.
            zone = int(item['id'][:2])
            if not (int((basin.bounds[0]+180)//6)+1 <= zone <= int((basin.bounds[2]+180)//6)+1): continue
        if geometry.intersects(basin): selected.append(item)
    identifiers = [i['id'] for i in selected]
    if len(set(identifiers)) != len(identifiers): raise ValueError('Duplicate source item')
    return sorted(selected, key=lambda f:f['id'])


def catalog(dataset, year, basin, folder, *, allow_download=True):
    path = folder/'catalog.json'
    query = {'collections':[COLLECTIONS[dataset]],'bbox':list(basin.bounds),'limit':1000 if dataset=='nasadem' else 100}
    if year: query['datetime'] = f'{year}-01-01T00:00:00Z/{year}-12-31T23:59:59Z'
    query_path = folder/'query.json'
    if path.exists():
        if json.loads(query_path.read_text(encoding='utf-8')) != query: raise ValueError('Cached catalog query changed')
        return select_items(json.loads(path.read_text(encoding='utf-8'))['features'], basin, dataset, year)
    if not allow_download:raise ValueError('Missing catalog; allow_download required')
    save(query_path, query)
    url, method, body = 'https://planetarycomputer.microsoft.com/api/stac/v1/search','POST',query
    items, seen = [], set()
    for page in range(100):
        signature = json.dumps([url,method,body],sort_keys=True)
        if signature in seen: raise ValueError('Repeated pagination')
        seen.add(signature)
        r = requests.request(method,url,**({'json':body} if method=='POST' else {}),timeout=120)
        r.raise_for_status(); payload = r.json(); save(folder/'pages'/f'{page:03d}.json',payload)
        items.extend(payload['features'])
        link = next((l for l in payload['links'] if l['rel']=='next'),None)
        if not link: break
        url,method,body = next_request(link,body)
    else: raise ValueError('Pagination limit')
    save(path,{'type':'FeatureCollection','features':items,'complete_pagination':True})
    return select_items(items,basin,dataset,year)


def download(item, dataset, *, allow_download=True):
    key = 'data' if dataset == 'esri' else 'elevation'
    asset = item['assets'][key]; url = asset['href']
    path = STORE/dataset/(item['id']+'.tif'); proof_path = path.with_suffix('.source.json')
    if path.exists() and proof_path.exists():
        proof = json.loads(proof_path.read_text(encoding='utf-8'))
        if proof['source_url'] != url or proof['sha256'] != digest(path): raise ValueError('Cached source mismatch')
        return path, proof
    if not allow_download:raise ValueError('Missing source tile; allow_download required')
    signed = signed_url(url)
    path.parent.mkdir(parents=True,exist_ok=True); partial = path.with_suffix('.partial')
    with requests.get(signed,stream=True,timeout=(30,180)) as response:
        # Never persist temporary signed credentials or the signed response URL.
        if response.status_code != 200: raise RuntimeError(f'Source download failed: HTTP {response.status_code}')
        count = 0
        with partial.open('wb') as stream:
            for chunk in response.iter_content(1024*1024):
                count += len(chunk)
                if count > 2_000_000_000: raise ValueError('Unexpected source size')
                stream.write(chunk)
        expected = int(response.headers.get('Content-Length',0))
        if expected and expected != count: raise ValueError('Incomplete download')
        if asset.get('file:size') and asset['file:size'] != count: raise ValueError('Catalog size mismatch')
        proof = {'item_id':item['id'],'source_url':url,'sha256':digest(partial),'bytes':count,
                 'local_path':path.relative_to(ROOT).as_posix(),'etag':response.headers.get('ETag'),
                 'retrieved_at':datetime.now(timezone.utc).isoformat()}
    partial.replace(path); save(proof_path,proof)
    print(json.dumps({'downloaded':item['id'],'bytes':count}),flush=True)
    return path, proof


def run(dataset, year=None, *, output=None, allow_download=True, scope_manifest=None):
    if scope_manifest is not None and output is None:raise ValueError("New scope requires isolated output")
    folder = Path(output).resolve() if output is not None else BASE/(f'esri-{year}' if dataset=='esri' else dataset)
    folder.mkdir(parents=True,exist_ok=True)
    from scripts.basin_analysis_scope import load_analysis_scope
    analysis=load_analysis_scope(scope_manifest) if scope_manifest is not None else None
    if analysis is not None:
        boundary=analysis['boundary_path'];basin=analysis['basin'];zones_path=analysis['zones_path'];zones=analysis['zones']
        profile=analysis['profile'];grid=profile['transform'];dims=(profile['height'],profile['width'])
        project=Transformer.from_crs(4326,6933,always_xy=True).transform
    else:
        boundary = ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
        scope = json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
        if digest(boundary) != scope['boundary']['sha256']: raise ValueError('Boundary mismatch')
        basin = unary_union([shape(f['geometry']) for f in json.loads(boundary.read_text(encoding='utf-8'))['features']])
        zones_path = ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
        zones = sorted(json.loads(zones_path.read_text(encoding='utf-8'))['features'],key=lambda f:str(f['properties']['HYBAS_ID']))
        validate_zones(zones,basin)
        project = Transformer.from_crs(4326,6933,always_xy=True).transform
        with rasterio.open(ROOT/'output/geoai-baseline/dem-basin-300m.tif') as template:
            profile = template.profile.copy(); grid = template.transform; dims = template.shape
    labels = rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=dims,transform=grid,dtype='uint16')
    nodata,dtype,kind = (0,'uint8','landcover') if dataset=='esri' else (-9999,'float32','dem')
    result = np.full(dims,nodata,dtype=dtype)
    items = catalog(dataset,year,basin,folder,allow_download=allow_download)
    if not items: raise ValueError('No intersecting source items')
    print(json.dumps({'dataset':dataset,'year':year,'source_tiles':len(items)}),flush=True)
    proofs = []
    with ThreadPoolExecutor(3) as pool:
        for path,proof in pool.map(lambda item:download(item,dataset,allow_download=allow_download),items):
            temporary = np.full(dims,nodata,dtype=dtype)
            with rasterio.open(path) as src:
                if not src.crs or src.count != 1: raise ValueError('Invalid source raster')
                reproject(rasterio.band(src,1),temporary,src_transform=src.transform,src_crs=src.crs,src_nodata=src.nodata,
                          dst_transform=grid,dst_crs='EPSG:6933',dst_nodata=nodata,
                          resampling=Resampling.nearest if dataset=='esri' else Resampling.bilinear,num_threads=2)
                proof.update(native_crs=str(src.crs),native_shape=list(src.shape),native_resolution=list(src.res))
            good = (temporary != nodata) & np.isfinite(temporary)
            if dataset=='esri' and not np.isin(temporary[good],[1,2,4,5,7,8,9,10,11]).all(): raise ValueError('Unexpected landcover class')
            result[good] = temporary[good]; proofs.append(proof)
            print(json.dumps({'processed':path.name,'count':len(proofs),'total':len(items)}),flush=True)
    result[labels==0] = nodata
    output = folder/'basin-300m.tif';profile.update(dtype=dtype,nodata=nodata,count=1)
    with rasterio.open(output,'w',**profile) as dst: dst.write(result,1)
    rows = summarize(result,labels,analysis['zone_ids'] if analysis else [str(f['properties']['HYBAS_ID']) for f in zones],kind,nodata,aggregate_id=analysis['aggregate_id'] if analysis else 'ili-balkhash-full-basin')
    save(folder/'manifest.json',{'dataset':'Esri annual landcover V2' if dataset=='esri' else 'NASADEM HGT v001 (reprocessed SRTM)',
         'collection':COLLECTIONS[dataset],'year':year,'boundary_sha256':digest(boundary),'zones_sha256':digest(zones_path),
         'raster_path':output.relative_to(ROOT).as_posix(),'raster_sha256':digest(output),'sources':proofs,
         'catalog_path':(folder/'catalog.json').relative_to(ROOT).as_posix(),'catalog_sha256':digest(folder/'catalog.json'),
         'analysis_crs':'EPSG:6933','analysis_resolution_m':300,'records':rows,'zone_count':len(zones),'scope_id':analysis['scope_id'] if analysis else 'ili-balkhash-connected-v1',
         'source_url':'https://livingatlas.arcgis.com/landcover/' if dataset=='esri' else 'https://doi.org/10.5067/MEaSUREs/NASADEM/NASADEM_HGT.001',
         'limitations':['300m derived grid; not native-resolution area statistics.','Each year/product remains separate; classification differences are not validated land change.',
                        'NASADEM is a reprocessing of SRTM, not the original SRTMGL1 release.','No-data retained; coverage is not accuracy.']})
    print(json.dumps({'complete':folder.name,'valid_fraction':rows[0]['valid_fraction']}),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',choices=['esri','nasadem'],required=True)
    p.add_argument('--years',nargs='+',type=int,default=list(range(2017,2024)))
    p.add_argument('--scope-manifest');p.add_argument('--output',type=Path);args=p.parse_args()
    if args.dataset=='esri':
        for year in args.years: run('esri',year,scope_manifest=args.scope_manifest,output=args.output/f'esri-{year}' if args.output else None)
    else: run('nasadem',scope_manifest=args.scope_manifest,output=args.output)
