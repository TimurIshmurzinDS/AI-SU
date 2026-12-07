"""Archive public source rasters and produce explicitly sampled 300 m basin baselines."""
from pathlib import Path
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import math
from urllib.parse import urlsplit
import numpy as np
import requests
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.warp import reproject, Resampling
from pyproj import Transformer
from shapely.geometry import shape, mapping
from shapely.ops import transform, unary_union
from shapely import make_valid

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'output/geoai-baseline'
STORE = ROOT / 'AI-For-Energy-parser/storage/evidence/geoai_baseline'
RESOLUTION = 300


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + '.partial')
    partial.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf-8')
    partial.replace(path)


def source_url(url):
    if url.startswith('s3://'):
        bucket, key = url[5:].split('/', 1)
        return f'https://{bucket}.s3.amazonaws.com/{key}'
    return url


def validate_zones(zones, basin):
    if len(zones) != 193 or len({str(f['properties']['HYBAS_ID']) for f in zones}) != 193:
        raise ValueError('Exactly 193 unique subbasin identities required')
    polygons = [make_valid(shape(f['geometry'])) for f in zones]
    if any(p.is_empty or not p.is_valid or p.geom_type not in ('Polygon','MultiPolygon') for p in polygons):
        raise ValueError('Invalid subbasin polygon after make_valid')
    merged = unary_union(polygons)
    if merged.symmetric_difference(basin).area > max(1e-9,basin.area*1e-9):
        raise ValueError('Subbasin union differs from reviewed boundary')
    if sum(p.area for p in polygons) - merged.area > max(1e-9,basin.area*1e-9):
        raise ValueError('Subbasin interiors overlap')
    for feature, polygon in zip(zones,polygons):
        feature['geometry'] = mapping(polygon)


def summarize(values, labels, zone_ids, kind, nodata, *, aggregate_id="ili-balkhash-full-basin"):
    rows = []
    for number, identifier in [(None, aggregate_id)] + list(enumerate(zone_ids, 1)):
        inside = labels > 0 if number is None else labels == number
        good = inside & np.isfinite(values) & (values != nodata)
        n, valid = int(inside.sum()), int(good.sum())
        row = dict(zone_id=identifier, grid_pixels=n, valid_pixels=valid,
                   grid_area_km2=n * .09, missing_grid_area_km2=(n-valid)*.09,
                   valid_fraction=valid/n if n else None)
        sample = values[good]
        if kind == 'dem':
            row.update(mean_elevation_m=float(sample.mean(dtype=np.float64)) if valid else None,
                       min_elevation_m=float(sample.min()) if valid else None,
                       max_elevation_m=float(sample.max()) if valid else None)
        else:
            classes, counts = np.unique(sample, return_counts=True)
            row['class_grid_area_km2'] = {str(int(c)): int(n)*.09 for c,n in zip(classes,counts)}
        rows.append(row)
    return rows


def next_request(link, body):
    url = link['href'];parts = urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in {'earth-search.aws.element84.com','planetarycomputer.microsoft.com'}:
        raise ValueError('Untrusted catalog pagination endpoint')
    method = link.get('method','GET').upper()
    if method not in {'GET','POST'}:
        raise ValueError('Unsupported catalog pagination method')
    next_body = {**body,**link.get('body',{})} if link.get('merge') else link.get('body',{})
    return url,method,next_body


def catalog(kind, basin, *, output=None):
    endpoint, collection = ('https://earth-search.aws.element84.com/v1/search', 'cop-dem-glo-90') if kind == 'dem' else ('https://planetarycomputer.microsoft.com/api/stac/v1/search', 'esa-worldcover')
    body = {'collections':[collection], 'bbox':list(basin.bounds), 'limit':100}
    items = []
    method = 'POST'
    pages = 0
    while endpoint:
        pages += 1
        if pages > 100:
            raise ValueError('Catalog pagination exceeded 100 pages')
        response = requests.request(method,endpoint, **({'json':body} if method=='POST' else {}), timeout=90)
        response.raise_for_status()
        payload = response.json()
        items.extend(f for f in payload['features'] if basin.intersects(shape(f['geometry'])) and (kind == 'dem' or '_2021_' in f['id']))
        link = next((x for x in payload.get('links',[]) if x['rel']=='next'), None)
        if link:
            endpoint,method,body = next_request(link,body)
        else:
            endpoint = None
    items = sorted({f['id']:f for f in items}.values(), key=lambda f:f['id'])
    save((Path(output) if output is not None else OUTPUT) / f'{kind}-catalog.json', {'type':'FeatureCollection','features':items})
    return items


def download(item, kind):
    asset = item['assets']['data' if kind=='dem' else 'map']
    url = source_url(asset['href'])
    if kind == 'landcover':
        # Public ESA distribution of the exact named v200/2021 product.
        url = 'https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/' + item['id'] + '_Map.tif'
    path = STORE / kind / (item['id'] + '.tif')
    proof_path = path.with_suffix('.source.json')
    if path.exists() and proof_path.exists():
        proof = json.loads(proof_path.read_text(encoding='utf-8'))
        if (digest(path) != proof['sha256'] or proof['source_url'] != url
                or proof['item_id'] != item['id'] or proof['bytes'] != path.stat().st_size):
            raise ValueError('Cached source checksum mismatch')
        return path, proof
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix('.partial')
    with requests.get(url, stream=True, timeout=(30,180)) as response:
        response.raise_for_status()
        expected = int(response.headers.get('Content-Length',0))
        total = 0
        with partial.open('wb') as stream:
            for chunk in response.iter_content(1024*1024):
                total += len(chunk)
                if total > 3_000_000_000:
                    raise ValueError('Source exceeded 3 GB bound')
                stream.write(chunk)
        if expected and total != expected:
            raise ValueError('Incomplete source transfer')
        proof = {'item_id':item['id'],'source_url':url,'catalog_asset_url':asset['href'],
                 'local_path':str(path.relative_to(ROOT)),
                 'bytes':total,'sha256':digest(partial),'etag':response.headers.get('ETag'),
                 'retrieved_at':datetime.now(timezone.utc).isoformat()}
    partial.replace(path)
    save(proof_path,proof)
    print(json.dumps({'downloaded':item['id'],'bytes':total}),flush=True)
    return path,proof


def run(kind, *, output=None, scope_manifest=None):
    if scope_manifest is not None and output is None:raise ValueError("New scope requires isolated output")
    folder=Path(output).resolve() if output is not None else OUTPUT
    from scripts.basin_analysis_scope import load_analysis_scope
    analysis=load_analysis_scope(scope_manifest) if scope_manifest is not None else None
    if analysis is not None:
        boundary=analysis['boundary_path'];basin=analysis['basin'];zones_path=analysis['zones_path'];zones=analysis['zones']
        profile=analysis['profile'];grid=profile['transform'];dims=(profile['height'],profile['width'])
        project=Transformer.from_crs(4326,6933,always_xy=True).transform
    else:
        boundary = ROOT / 'data/assessment_context/ili_balkhash_connected_basin.geojson'
        scope = json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
        if digest(boundary) != scope['boundary']['sha256']:
            raise ValueError('Reviewed boundary hash mismatch')
        basin = unary_union([shape(f['geometry']) for f in json.loads(boundary.read_text(encoding='utf-8'))['features']])
        zones_path = ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
        zones = sorted(json.loads(zones_path.read_text(encoding='utf-8'))['features'],key=lambda f:str(f['properties']['HYBAS_ID']))
        validate_zones(zones,basin)
        project = Transformer.from_crs(4326,6933,always_xy=True).transform
        west,south,east,north = transform(project,basin).bounds
        west,south = math.floor(west/300)*300,math.floor(south/300)*300
        east,north = math.ceil(east/300)*300,math.ceil(north/300)*300
        grid = from_origin(west,north,300,300)
        dims = (round((north-south)/300),round((east-west)/300))
    labels = rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=dims,transform=grid,dtype='uint16')
    nodata,dtype = (-9999,'float32') if kind=='dem' else (0,'uint8')
    result = np.full(dims,nodata,dtype=dtype)
    items = catalog(kind,basin,output=folder)
    if not items:
        raise ValueError('No source catalog items')
    print(json.dumps({'kind':kind,'source_count':len(items),'shape':dims}),flush=True)
    proofs = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for path,proof in pool.map(lambda item:download(item,kind),items):
            temporary = np.full(dims,nodata,dtype=dtype)
            with rasterio.open(path) as src:
                if src.crs is None or src.count != 1:
                    raise ValueError('Invalid source grid')
                reproject(source=rasterio.band(src,1), destination=temporary,
                          src_transform=src.transform,src_crs=src.crs,src_nodata=src.nodata,
                          dst_transform=grid,dst_crs='EPSG:6933',dst_nodata=nodata,
                          resampling=Resampling.bilinear if kind=='dem' else Resampling.nearest,
                          num_threads=2)
                proof['native_shape'] = list(src.shape)
                proof['native_resolution_degrees'] = list(src.res)
            good = temporary != nodata
            result[good] = temporary[good]
            proofs.append(proof)
            print(json.dumps({'processed':path.name,'count':len(proofs),'total':len(items)}),flush=True)
    result[labels==0] = nodata
    output = folder / f'{kind}-basin-300m.tif'
    output.parent.mkdir(parents=True,exist_ok=True)
    with rasterio.open(output,'w',driver='GTiff',width=dims[1],height=dims[0],count=1,
                       dtype=dtype,crs='EPSG:6933',transform=grid,nodata=nodata,compress='deflate',tiled=True) as dst:
        dst.write(result,1)
    rows = summarize(result,labels,analysis['zone_ids'] if analysis else [str(f['properties']['HYBAS_ID']) for f in zones],kind,nodata,aggregate_id=analysis['aggregate_id'] if analysis else 'ili-balkhash-full-basin')
    manifest = {'dataset':'Copernicus DEM GLO-90' if kind=='dem' else 'ESA WorldCover 2021 v200',
                'license':'proprietary (Copernicus DEM public access terms)' if kind=='dem' else 'CC-BY-4.0',
                'license_url':'https://spacedata.copernicus.eu/documents/20123/121286/CSCDA_ESA_Mission-specific+Annex_31_Oct_22.pdf' if kind=='dem' else 'https://creativecommons.org/licenses/by/4.0/',
                'analysis_resolution_m':300,'analysis_crs':'EPSG:6933','boundary_sha256':digest(boundary),
                'zones_sha256':digest(zones_path),'raster_path':str(output.relative_to(ROOT)),
                'zones_path':str(zones_path.relative_to(ROOT)),
                'catalog_path':str((folder/f'{kind}-catalog.json').relative_to(ROOT)),
                'catalog_sha256':digest(folder/f'{kind}-catalog.json'),
                'raster_sha256':digest(output),'sources':proofs,'zone_count':len(zones),
                'resampling':'bilinear' if kind=='dem' else 'nearest',
                'classification_classes':items[0]['assets']['map'].get('classification:classes',[]) if kind=='landcover' else [],
                'pixel_membership':'pixel centre in source L7 polygons','records':rows,
                'geometry_repair':'GEOS make_valid on source L7 rings; union and nonoverlap checked against reviewed basin at 1e-9 relative planar area tolerance',
                'limitations':['300 m analysis product, not original native resolution.',
                    'Grid-cell area estimates approximate polygon areas; no-data excluded and explicitly reported.',
                    'DEM is a surface model, not surveyed bare-earth elevation; do not infer engineering head.',
                    'Land-cover class areas are from nearest-neighbour sampling, not exact native 10 m class areas.',
                    'Full basin row overlaps subbasin rows and must not be summed with them.']}
    manifest['scope_id']=analysis['scope_id'] if analysis else 'ili-balkhash-connected-v1'
    save(folder/f'{kind}-manifest.json',manifest)
    print(json.dumps({'complete':kind,'valid_fraction':rows[0]['valid_fraction'],'raster':str(output)}),flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',choices=['dem','landcover'],required=True)
    parser.add_argument('--scope-manifest');parser.add_argument('--output',type=Path)
    args=parser.parse_args();run(args.dataset,output=args.output,scope_manifest=args.scope_manifest)

