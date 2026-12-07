"""Archive CHIRPS v3 regional windows and compute geodesic area-weighted rainfall.

Regional window hashes authenticate the archived read, not the complete remote COG.
Precipitation volume is a grid estimate over valid area, never observed runoff.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import math
import time

import numpy as np
from pyproj import Geod
import rasterio
from rasterio.windows import from_bounds, Window
import requests
from shapely.geometry import box, shape, mapping
from shapely.ops import unary_union
from shapely.prepared import prep

ROOT=Path(__file__).resolve().parents[1]
BASE='https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/global/cogs/'
GEOD=Geod(ellps='WGS84')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def polygon_weights(geometry, transform, array_shape):
    polygon=shape(geometry)
    if polygon.is_empty or not polygon.is_valid or polygon.geom_type not in {'Polygon','MultiPolygon'}:
        raise ValueError('Valid polygon required')
    if transform.b or transform.d or transform.a<=0 or transform.e>=0:
        raise ValueError('North-up longitude/latitude grid required')
    prepared=prep(polygon)
    weights=np.zeros(array_shape,dtype='float64')
    w=from_bounds(*polygon.bounds,transform=transform)
    for row in range(max(0,math.floor(w.row_off)),min(array_shape[0],math.ceil(w.row_off+w.height))):
        for col in range(max(0,math.floor(w.col_off)),min(array_shape[1],math.ceil(w.col_off+w.width))):
            west,north=transform*(col,row)
            east,south=transform*(col+1,row+1)
            cell=box(west,south,east,north)
            if prepared.intersects(cell):
                intersection=cell if prepared.contains(cell) else polygon.intersection(cell)
                if intersection.area>0:
                    weights[row,col]=abs(GEOD.geometry_area_perimeter(intersection)[0])
    return weights


def zonal_month(values,weights):
    values=np.asarray(values)
    weights=np.asarray(weights)
    if values.shape!=weights.shape or not np.isfinite(weights).all() or (weights<0).any() or weights.sum()<=0:
        raise ValueError('Finite nonnegative positive-area weights matching raster required')
    valid=np.isfinite(values)&(values>=0)&(weights>0)
    total=float(weights[weights>0].sum())
    valid_area=float(weights[valid].sum())
    volume=float((values[valid]*weights[valid]).sum()/1000) if valid_area else None
    return {'precipitation_mm':volume*1000/valid_area if valid_area else None,
        'precipitation_volume_m3':volume,'valid_area_m2':valid_area,'grid_intersection_area_m2':total,
        'valid_area_fraction':min(1.0,valid_area/total),'valid_pixels':int(valid.sum()),
        'intersecting_pixels':int((weights>0).sum()),
        'status':'COMPLETE_GRID_COVERAGE' if valid_area/total>=1-1e-10 else 'PARTIAL_SPATIAL_COVERAGE',
        'metric_basis':'GRIDDED_PRECIPITATION_ESTIMATE_NOT_RUNOFF'}


def read_geometry(path):
    payload=json.loads(Path(path).read_text(encoding='utf-8'))
    features=payload.get('features',[payload]) if payload.get('type')=='FeatureCollection' else [payload]
    geometries=[shape(f.get('geometry',f)) for f in features]
    polygon=unary_union(geometries)
    if polygon.is_empty or not polygon.is_valid or polygon.geom_type not in {'Polygon','MultiPolygon'}:
        raise ValueError('Valid watershed geometry required')
    return polygon


def polygonal_intersection(geometry, basin):
    """Discard zero-area boundary lines from otherwise polygonal intersections."""
    intersection=geometry.intersection(basin)
    def polygons(part):
        if part.geom_type=='Polygon':
            yield part
        elif hasattr(part,'geoms'):
            for child in part.geoms:
                yield from polygons(child)
    return unary_union(list(polygons(intersection)))


def download_cog(url,path):
    """One streamed request avoids excessive remote byte-range requests."""
    path=Path(path)
    sidecar=path.with_suffix('.source.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and sidecar.exists():
        metadata=json.loads(sidecar.read_text(encoding='utf-8'))
        if metadata.get('url')!=url or digest(path)!=metadata.get('sha256'):
            raise ValueError('Archived full source checksum or identity mismatch')
        return path,metadata
    temporary=path.with_suffix('.partial')
    try:
        with requests.get(url,stream=True,timeout=(30,90)) as response:
            response.raise_for_status()
            size=0
            with temporary.open('wb') as output:
                for chunk in response.iter_content(chunk_size=1_048_576):
                    size+=len(chunk)
                    if size>64*1024*1024:raise ValueError('CHIRPS source exceeds 64 MiB bound')
                    output.write(chunk)
            metadata={'url':url,'etag':response.headers.get('ETag'),
                'last_modified':response.headers.get('Last-Modified'),
                'retrieved_at':datetime.now(timezone.utc).isoformat(),'sha256':digest(temporary)}
        temporary.replace(path)
        sidecar.write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    finally:
        temporary.unlink(missing_ok=True)
    return path,metadata


def fetch_window(month,bounds,root):
    datetime.strptime(month,'%Y-%m')
    url=BASE+f'chirps-v3.0.{month.replace("-",".")}.cog'
    key=hashlib.sha256(json.dumps(list(bounds)).encode()).hexdigest()[:12]
    path=Path(root)/f'chirps-v3-{month}-{key}.tif'
    metadata_path=path.with_suffix('.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and metadata_path.exists():
        metadata=json.loads(metadata_path.read_text(encoding='utf-8'))
        if (metadata.get('month')!=month or metadata.get('source_url')!=url
                or metadata.get('unit')!='mm per calendar month'
                or metadata.get('hash_scope')!='ARCHIVED_REGIONAL_PIXEL_WINDOW_NOT_COMPLETE_REMOTE_COG'):
            raise ValueError('Archived CHIRPS source identity mismatch')
        if digest(path)!=metadata['window_sha256'] or metadata['requested_bounds']!=list(bounds):
            raise ValueError('Archived CHIRPS window checksum or scope mismatch')
        with rasterio.open(path) as cached:
            _validate_grid(cached,bounds)
        return path,metadata
    source_path,source_metadata=download_cog(url,Path(root)/'sources'/url.rsplit('/',1)[-1])
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.cog',GDAL_HTTP_TIMEOUT='60'):
        with rasterio.open(source_path) as source:
            _validate_grid(source,bounds)
            raw=from_bounds(*bounds,transform=source.transform)
            left,top=math.floor(raw.col_off),math.floor(raw.row_off)
            window=Window(left,top,math.ceil(raw.col_off+raw.width)-left,math.ceil(raw.row_off+raw.height)-top)
            values=source.read(1,window=window,masked=True).filled(-9999)
            profile={'driver':'GTiff','height':values.shape[0],'width':values.shape[1],
                'count':1,'dtype':'float32','crs':source.crs,'transform':source.window_transform(window),
                'nodata':-9999,'compress':'deflate'}
            temp=path.with_suffix('.tmp.tif')
            with rasterio.open(temp,'w',**profile) as target:
                target.write(values.astype('float32'),1)
            temp.replace(path)
    metadata={'source_url':url,'source_name':'CHIRPS v3.0 monthly final','month':month,
        'retrieved_at':source_metadata['retrieved_at'],'etag':source_metadata.get('etag'),
        'last_modified':source_metadata.get('last_modified'),'requested_bounds':list(bounds),
        'complete_source_sha256':source_metadata['sha256'],
        'window_sha256':digest(path),'hash_scope':'ARCHIVED_REGIONAL_PIXEL_WINDOW_NOT_COMPLETE_REMOTE_COG',
        'unit':'mm per calendar month','method':'No resampling; native 0.05-degree pixel window'}
    metadata_path.write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    return path,metadata


def _validate_grid(dataset,bounds):
    if (dataset.crs!=rasterio.crs.CRS.from_epsg(4326) or dataset.count!=1
            or any(abs(res-.05)>1e-6 for res in dataset.res)
            or dataset.scales!=(1.0,) or dataset.offsets!=(0.0,)):
        raise ValueError('Unexpected CHIRPS grid or pixel scaling')
    if not box(*dataset.bounds).covers(box(*bounds)):
        raise ValueError('CHIRPS does not cover the entire requested basin bounds')


def fetch_with_retry(month,bounds,root):
    for attempt in range(4):
        try:
            return fetch_window(month,bounds,root)
        except (requests.RequestException,rasterio.errors.RasterioIOError) as exc:
            if attempt==3:raise
            response=getattr(exc,'response',None)
            retry=response.headers.get('Retry-After') if response is not None else None
            delay=max(30*(attempt+1),float(retry)) if retry and retry.isdigit() else 30*(attempt+1)
            print(f'Retry {month} after {delay:g}s: {type(exc).__name__}',flush=True)
            time.sleep(delay)


def build(geometry_path,months,*,zones_path=None,archive_root=None,scope_manifest=None,source_fetcher=None):
    if not months or len(set(months))!=len(months):
        raise ValueError('Nonempty distinct month sequence required')
    scope=None
    if scope_manifest:
        from scripts.basin_analysis_scope import load_analysis_scope
        scope=load_analysis_scope(scope_manifest)
        geometry_path=scope['boundary_path'];zones_path=scope['zones_path']
    basin=read_geometry(geometry_path)
    zones=[(scope['aggregate_id'] if scope else 'ili-balkhash-full-basin',basin)]
    if zones_path:
        payload=json.loads(Path(zones_path).read_text(encoding='utf-8'))
        for index,feature in enumerate(payload['features']):
            properties=feature.get('properties') or {}
            identifier=str(properties[scope['zone_id_field']]) if scope else str(feature.get('id') or properties.get('HYBAS_ID') or properties.get('Hybas_id') or index)
            polygon=polygonal_intersection(shape(feature['geometry']),basin)
            if not polygon.is_empty and polygon.area>0:
                zones.append((identifier,polygon))
    if len({identifier for identifier,_ in zones})!=len(zones):
        raise ValueError('Duplicate zone identity')
    archive_root=archive_root or ROOT/'AI-For-Energy-parser/storage/evidence/chirps_v3'
    windows=[]
    for month in months:
        windows.append((source_fetcher or fetch_with_retry)(month,basin.bounds,archive_root))
        print(f'Archived {month}',flush=True)
    with rasterio.open(windows[0][0]) as first:
        grid_transform,grid_shape=first.transform,first.shape
    weights={identifier:polygon_weights(mapping(polygon),grid_transform,grid_shape) for identifier,polygon in zones}
    observations=[]
    for (path,metadata),month in zip(windows,months):
        with rasterio.open(path) as dataset:
            if dataset.transform!=grid_transform or dataset.shape!=grid_shape:
                raise ValueError('CHIRPS grid changed between months')
            values=dataset.read(1)
        for identifier,_ in zones:
            observations.append({'zone_id':identifier,'month':month,**zonal_month(values,weights[identifier]),
                'source_window_sha256':metadata['window_sha256']})
    result={'schema_version':'ili-balkhash-precipitation/v1','dataset':'CHIRPS v3.0',
        'dataset_url':'https://www.chc.ucsb.edu/data/chirps3','geometry_sha256':digest(geometry_path),
        'zones_sha256':digest(zones_path) if zones_path else None,
        'spatial_scope':'Entire supplied reviewed watershed; no administrative country clipping',
        'aggregation':'Geodesic WGS84 polygon-cell intersection area weighted mean; native grid, no resampling',
        'sources':[metadata for _,metadata in windows],
        'zones':[{'zone_id':identifier,'geodesic_area_m2':abs(GEOD.geometry_area_perimeter(polygon)[0])} for identifier,polygon in zones],
        'observations':observations,'limitations':[
            'Satellite and station blended precipitation estimates, not measured discharge or usable hydropower.',
            'Mountain terrain, snow and gauge coverage may affect precipitation accuracy.',
            'Valid-pixel coverage is not an accuracy score; missing area is not filled with zero.',
            'Precipitation volume is the integral over valid pixels only and is not reservoir inflow.',
            'All polygons are intersected with the reviewed watershed; subbasins must not be summed with the full-basin row.']}
    if scope:
        result.update(scope_id=scope['scope_id'],scope_manifest_sha256=digest(scope['manifest_path']),
            spatial_scope='Supplied checksum-verified analytical boundary and complete zone partition')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--geometry',type=Path,required=True)
    parser.add_argument('--zones',type=Path)
    parser.add_argument('--months',nargs='+',required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'data/assessment_context/ili_balkhash_precipitation.json')
    args=parser.parse_args()
    result=build(args.geometry,args.months,zones_path=args.zones)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps({'months':len(result['sources']),'zones':len(result['zones']),'observations':len(result['observations'])}))


if __name__=='__main__':
    main()
