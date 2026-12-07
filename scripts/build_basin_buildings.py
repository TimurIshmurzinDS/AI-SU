"""Archive Microsoft footprint tiles selected by the full reviewed basin, not country."""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re

import requests
from pyproj import Transformer
from shapely.geometry import box, shape, mapping
from shapely.ops import unary_union, transform
from shapely.strtree import STRtree
from shapely import prepare

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/basin-coverage/geoai-20261117/buildings'
STORE=ROOT/'AI-For-Energy-parser/storage/evidence/microsoft_buildings_20260813'
INDEX='https://bfppub.blob.core.windows.net/%24web/2026-08-13/dataset-links.csv'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False),encoding='utf-8')


def size_bytes(text):
    m=re.fullmatch(r'\s*([\d.]+)\s*(B|KB|MB|GB)\s*',text.upper())
    if not m:
        raise ValueError('Unknown size '+text)
    return int(float(m[1])*{'B':1,'KB':1000,'MB':1000000,'GB':1000000000}[m[2]])


def quadkey_bounds(key):
    if not key or any(c not in '0123' for c in key):
        raise ValueError('Invalid quadkey')
    x=y=0
    for c in key:
        x=2*x+(int(c)&1)
        y=2*y+((int(c)>>1)&1)
    n=2**len(key)
    lon=lambda t: t/n*360-180
    lat=lambda t: math.degrees(math.atan(math.sinh(math.pi*(1-2*t/n))))
    return lon(x),lat(y+1),lon(x+1),lat(y)


def select_tiles(rows,basin):
    return [r for r in rows if box(*quadkey_bounds(r['QuadKey'])).intersection(basin).area>0]


def clip_building(feature,basin):
    geom=shape(feature['geometry'])
    if geom.geom_type not in ('Polygon','MultiPolygon') or not geom.is_valid:
        raise ValueError('Invalid footprint polygon')
    if not basin.intersects(geom):
        return None
    if basin.covers(geom):
        return geom
    clipped=geom.intersection(basin)
    if clipped.area==0:
        return None
    return clipped


def download(url,path,limit):
    proof_path=path.with_suffix(path.suffix+'.source.json')
    if path.exists() and proof_path.exists():
        proof=json.loads(proof_path.read_bytes())
        if proof['url']!=url or proof['sha256']!=digest(path):
            raise ValueError('Cached source mismatch')
        return proof
    path.parent.mkdir(parents=True,exist_ok=True)
    partial=path.with_suffix(path.suffix+'.partial')
    with requests.get(url,stream=True,timeout=(20,120)) as r:
        r.raise_for_status()
        length=int(r.headers.get('Content-Length',0))
        if length>limit:
            raise ValueError('Download exceeds bound')
        total=0
        with partial.open('wb') as f:
            for chunk in r.iter_content(1024*1024):
                total+=len(chunk)
                if total>limit:
                    raise ValueError('Download exceeds bound')
                f.write(chunk)
        if length and total!=length:
            raise ValueError('Incomplete download')
        proof={'url':url,'bytes':total,'sha256':digest(partial),'etag':r.headers.get('ETag'),
               'retrieved_at_utc':datetime.now(timezone.utc).isoformat(),'local_path':path.relative_to(ROOT).as_posix()}
    partial.replace(path)
    save(proof_path,proof)
    return proof


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--estimate-only',action='store_true')
    args=parser.parse_args()
    boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_bytes())
    if digest(boundary)!=scope['boundary']['sha256']:
        raise ValueError('Reviewed boundary changed')
    basin=shape(json.loads(boundary.read_bytes())['features'][0]['geometry'])
    prepare(basin)
    STORE.mkdir(parents=True,exist_ok=True)
    index_path=STORE/'dataset-links.csv'
    index_proof=download(INDEX,index_path,30_000_000)
    with index_path.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    selected=select_tiles(rows,basin)
    expected=sum(size_bytes(r['Size']) for r in selected)
    plan={'index_provenance':index_proof,'index_rows':len(rows),'selected_tiles':len(selected),
          'estimated_compressed_bytes':expected,'selected_provider_regions':dict(Counter(r['Location'] for r in selected)),
          'boundary_sha256':digest(boundary),'selection':'positive-area intersection of quadkey envelope with reviewed basin; no country filter',
          'rows':selected}
    save(OUT/'download-plan.json',plan)
    print(json.dumps({k:v for k,v in plan.items() if k not in ('rows','index_provenance')}),flush=True)
    if args.estimate_only:
        return
    if expected>2_000_000_000:
        raise ValueError('Selected download estimate exceeds 2 GB bound')
    def get(row):
        safe=re.sub(r'[^A-Za-z0-9_-]','_',row['Location'])
        path=STORE/safe/(row['QuadKey']+'.csv.gz')
        proof=download(row['Url'],path,500_000_000)
        print(json.dumps({'tile':row['QuadKey'],'region':row['Location'],'bytes':proof['bytes']}),flush=True)
        return row,path,proof
    with ThreadPoolExecutor(max_workers=4) as pool:
        acquired=list(pool.map(get,selected))
    zones=json.loads((ROOT/'output/basin-coverage/hydrobasins-l7-full-connected.geojson').read_bytes())['features']
    zone_geoms=[shape(z['geometry']) for z in zones]
    if len(zones)!=193 or unary_union(zone_geoms).symmetric_difference(basin).area>basin.area*1e-9:
        raise ValueError('Expected full 193-zone coverage')
    tree=STRtree(zone_geoms)
    counts=[0]*len(zones)
    seen=set()
    total=kept=duplicates=outside=0
    invalid=[]
    sources=[]
    target=OUT/'basin-building-footprints.geojsonl'
    partial=target.with_suffix('.partial')
    with partial.open('w',encoding='utf-8') as out:
        for row,path,proof in acquired:
            scanned=selected_count=0
            with gzip.open(path,'rt',encoding='utf-8') as stream:
                for lineno,line in enumerate(stream,1):
                    if not line.strip():
                        continue
                    feature=json.loads(line)
                    total+=1;scanned+=1
                    try:
                        geom=clip_building(feature,basin)
                    except (KeyError,ValueError) as exc:
                        invalid.append({'tile':row['QuadKey'],'region':row['Location'],'line':lineno,'reason':str(exc)})
                        continue
                    if geom is None:
                        outside+=1
                        continue
                    key=hashlib.sha256(geom.normalize().wkb).hexdigest()
                    if key in seen:
                        duplicates+=1
                        continue
                    seen.add(key)
                    properties={'footprint_id':key,'provider_region':row['Location'],'quadkey':row['QuadKey'],
                                'source_line':lineno,'source_sha256':proof['sha256'],
                                'source_properties':feature.get('properties',{}),
                                'license':'CDLA-Permissive-2.0','geometry_clipped':not shape(feature['geometry']).equals(geom)}
                    out.write(json.dumps({'type':'Feature','id':key,'geometry':mapping(geom),'properties':properties},ensure_ascii=False,allow_nan=False)+'\n')
                    for i in tree.query(geom,predicate='intersects'):
                        counts[i]+=1
                    kept+=1;selected_count+=1
            sources.append({**proof,'region':row['Location'],'quadkey':row['QuadKey'],'scanned_features':scanned,'retained_features':selected_count})
            print(json.dumps({'processed':row['QuadKey'],'basin_features_so_far':kept}),flush=True)
    partial.replace(target)
    tile_cover=unary_union([box(*quadkey_bounds(r['QuadKey'])) for r in selected]).intersection(basin)
    project=Transformer.from_crs(4326,6933,always_xy=True).transform
    area=transform(project,basin).area
    coverage=transform(project,tile_cover).area/area
    missing=basin.difference(tile_cover)
    save(OUT/'unrepresented-tile-envelope-area.geojson',{'type':'FeatureCollection','features':[] if missing.is_empty else [{'type':'Feature','geometry':mapping(missing),'properties':{'semantics':'NO_SELECTED_TILE_ENVELOPE_NOT_PROOF_OF_NO_BUILDINGS'}}]})
    manifest={'schema_version':'basin-microsoft-buildings-v1','dataset':'Microsoft Global ML Building Footprints',
              'release':'2026-08-13','license':'CDLA-Permissive-2.0','license_url':'https://cdla.dev/permissive-2-0/',
              'source_documentation':'https://github.com/microsoft/GlobalMLBuildingFootprints',
              'boundary_sha256':digest(boundary),'index_provenance':index_proof,
              'selection':plan['selection'],'selected_tiles':len(selected),'downloaded_tiles':len(acquired),
              'selected_provider_regions':plan['selected_provider_regions'],'sources':sources,
              'raw_features':total,'retained_unique_clipped_features':kept,'exact_geometry_duplicates':duplicates,
              'outside_basin_features':outside,'invalid_features':invalid,
              'footprints_path':target.relative_to(ROOT).as_posix(),'footprints_sha256':digest(target),
              'tile_envelope_fraction_of_basin':coverage,'unrepresented_tile_envelope_area_km2':transform(project,missing).area/1e6,
              'complete_selected_tile_download':len(acquired)==len(selected),'building_census_completeness':None,
              'zones':[{'zone_id':str(z['properties']['HYBAS_ID']),'intersecting_building_footprints':counts[i]} for i,z in enumerate(zones)],
              'limitations':['Quadkey envelopes are not actual imagery/detection masks; country-partitioned tiles may contain only part of envelope.',
                            'No index tile does not mean no buildings. Global product completeness and detection quality unknown.',
                            'Exact geometric duplicates removed; near-duplicate detections and other errors may remain.',
                            'Footprints crossing subbasin boundaries count in each intersecting zone; zone counts are not additive.',
                            'Downloaded all selected index rows; no country filter excludes Chinese or other headwaters.']}
    save(OUT/'manifest.json',manifest)
    print(json.dumps({k:manifest[k] for k in ('retained_unique_clipped_features','selected_provider_regions','tile_envelope_fraction_of_basin')}),flush=True)


if __name__=='__main__':
    main()
