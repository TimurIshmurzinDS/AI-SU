"""Reproduce CHIRPS history from verified USGS final rasters; preview by default.

Default invocation verifies cached additions and previews their merge without writes.
--acquire recalculates from cached rasters; network requires --allow-download.
--apply preserves content-addressed backups before updating the active publication.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import build_basin_precipitation as kernel
import rasterio
from rasterio.windows import from_bounds, Window

DATA=ROOT/'data/assessment_context'
BASE='https://edcintl.cr.usgs.gov/downloads/sciweb1/shared/fews/web/global/monthly/chirps/final/downloads/monthly/'
CACHE=ROOT/'AI-For-Energy-parser/storage/evidence/chirps_v3_usgs_final'

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))

def atomic_save(path,payload):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.partial')
    temporary.write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
    temporary.replace(path)

def validate_publication(value):
    zones=[z['zone_id'] for z in value['zones']]
    months=[s['month'] for s in value['sources']]
    keys=[(r['month'],r['zone_id']) for r in value['observations']]
    if len(set(zones))!=len(zones) or len(set(months))!=len(months) or len(set(keys))!=len(keys):
        raise ValueError('duplicate source, zone or observation')
    if not zones or not months or set(keys)!={(m,z) for m in months for z in zones}:
        raise ValueError('incomplete zone-month matrix')

def merge_publications(existing,addition):
    for value in (existing,addition):validate_publication(value)
    if set(existing)!=set(addition):raise ValueError('publication schema keys differ')
    for key in existing:
        if key not in ('sources','observations') and existing[key]!=addition[key]:
            raise ValueError(f'publication metadata differs: {key}')
    merged=deepcopy(existing)
    for field,keyfn,label in [('sources',lambda r:r['month'],'source'),
                             ('observations',lambda r:(r['month'],r['zone_id']),'observation')]:
        rows={keyfn(r):deepcopy(r) for r in existing[field]}
        for row in addition[field]:
            key=keyfn(row)
            if key in rows and rows[key]!=row:raise ValueError(f'conflicting {label}: {key}')
            rows[key]=deepcopy(row)
        merged[field]=[rows[k] for k in sorted(rows)]
    validate_publication(merged)
    return merged

def fetch_mirror_window(month,bounds,*,allow_download=False):
    datetime.strptime(month,'%Y-%m')
    url=BASE+f'chirps-v3.0.{month.replace("-",".")}.tif'
    source=CACHE/'sources'/url.rsplit('/',1)[-1]
    if not allow_download and not(source.exists() and source.with_suffix('.source.json').exists()):
        raise ValueError(f'Uncached month {month}; --allow-download is required')
    source,proof=kernel.download_cog(url,source)
    path=CACHE/f'chirps-v3-{month}-basin.tif';side=path.with_suffix('.json')
    if path.exists() and side.exists():
        meta=read(side)
        if (meta['source_url']!=url or meta['requested_bounds']!=list(bounds)
            or meta['complete_source_sha256']!=proof['sha256'] or meta['window_sha256']!=kernel.digest(path)):
            raise ValueError('Cached mirror window identity/hash mismatch')
        with rasterio.open(path) as src:kernel._validate_grid(src,bounds)
        return path,meta
    with rasterio.open(source) as src:
        kernel._validate_grid(src,bounds)
        raw=from_bounds(*bounds,transform=src.transform)
        left,top=math.floor(raw.col_off),math.floor(raw.row_off)
        window=Window(left,top,math.ceil(raw.col_off+raw.width)-left,math.ceil(raw.row_off+raw.height)-top)
        values=src.read(1,window=window,masked=True).filled(-9999)
        tmp=path.with_suffix('.partial.tif')
        with rasterio.open(tmp,'w',driver='GTiff',height=values.shape[0],width=values.shape[1],count=1,
                           dtype='float32',crs=src.crs,transform=src.window_transform(window),nodata=-9999,compress='deflate') as target:
            target.write(values.astype('float32'),1)
        tmp.replace(path)
    meta={'source_url':url,'source_name':'CHIRPS v3.0 monthly final (USGS official mirror)',
          'month':month,'retrieved_at':proof['retrieved_at'],'etag':proof.get('etag'),
          'last_modified':proof.get('last_modified'),'requested_bounds':list(bounds),
          'complete_source_sha256':proof['sha256'],'window_sha256':kernel.digest(path),
          'hash_scope':'ARCHIVED_REGIONAL_PIXEL_WINDOW_NOT_COMPLETE_REMOTE_COG',
          'unit':'mm per calendar month','method':'No resampling; native 0.05-degree pixel window',
          'archive_path':path.relative_to(ROOT).as_posix(),'complete_source_archive_path':source.relative_to(ROOT).as_posix()}
    atomic_save(side,meta)
    return path,meta

def verify_archives(addition):
    for source in addition['sources']:
        for pathkey,hashkey in [('archive_path','window_sha256'),('complete_source_archive_path','complete_source_sha256')]:
            if kernel.digest(ROOT/source[pathkey])!=source[hashkey]:raise ValueError('Source archive checksum mismatch')
    fingerprints={s['month']:s['window_sha256'] for s in addition['sources']}
    if any(r['source_window_sha256']!=fingerprints[r['month']] for r in addition['observations']):
        raise ValueError('Observation source fingerprint mismatch')

def backup(path):
    target=path.with_name(path.stem+'.before-'+kernel.digest(path)[:16]+path.suffix)
    if target.exists() and target.read_bytes()!=path.read_bytes():raise ValueError('Backup conflict')
    if not target.exists():target.write_bytes(path.read_bytes())
    return target

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--months',nargs='+',default=[f'{y}-{m:02}' for y in (2023,2024) for m in range(1,13)])
    parser.add_argument('--addition',type=Path,default=DATA/'ili_balkhash_precipitation_2023_2024_20261117.json')
    parser.add_argument('--publication',type=Path,default=DATA/'ili_balkhash_precipitation.json')
    parser.add_argument('--acquire',action='store_true')
    parser.add_argument('--allow-download',action='store_true')
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if args.allow_download and not args.acquire:parser.error('--allow-download requires --acquire')
    if args.acquire:
        previous=kernel.fetch_with_retry
        try:
            kernel.fetch_with_retry=lambda month,bounds,root:fetch_mirror_window(month,bounds,allow_download=args.allow_download)
            addition=kernel.build(DATA/'ili_balkhash_connected_basin.geojson',args.months,
                zones_path=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson')
        finally:kernel.fetch_with_retry=previous
        atomic_save(args.addition,addition)
    addition=read(args.addition);verify_archives(addition)
    current=read(args.publication);merged=merge_publications(current,addition)
    if len(merged['zones'])!=194:raise ValueError('Expected all193 subbasins plus basin')
    if args.apply:
        if current!=merged:
            backup(args.publication);atomic_save(args.publication,merged)
        pending=DATA/'ili_balkhash_precipitation_pending.json'
        old=read(pending)
        if old.get('status')!='COMPLETE':
            history=backup(pending)
            status={'schema_version':old['schema_version'],'generated_at':datetime.now(timezone.utc).isoformat(),
                    'status':'COMPLETE','dataset':merged['dataset'],'requested_total_months':len(merged['sources']),
                    'completed_months':sorted(s['month'] for s in merged['sources']),'missing_months':[],
                    'existing_months':len(merged['sources']),'existing_observations':len(merged['observations']),
                    'target_unique_zone_month_pairs':len(merged['observations']),'zone_count':len(merged['zones']),
                    'geometry_sha256':merged['geometry_sha256'],'zones_sha256':merged['zones_sha256'],
                    'publication_sha256':kernel.digest(args.publication),'historical_pending_manifest':history.relative_to(ROOT).as_posix(),
                    'acquisition_evidence':'output/basin-coverage/geometry-coverage-audit-2026-11-17.json',
                    'limitations':merged['limitations']}
            atomic_save(pending,status)
    print(json.dumps({'applied':args.apply,'months':len(merged['sources']),'zones':len(merged['zones']),
                      'observations':len(merged['observations']),'additional_rows':len(merged['observations'])-len(current['observations'])}))

if __name__=='__main__':main()
