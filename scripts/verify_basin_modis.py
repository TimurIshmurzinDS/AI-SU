"""Verify downloaded MODIS provenance, output ranges, counts and spatial observability."""
import argparse,json,sys
from pathlib import Path
import numpy as np,rasterio
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import digest,save

def verify(kind):
    folder=ROOT/'output/basin-coverage/geoai-20261117'/('modis-annual-et' if kind=='et' else 'modis-snow-2024')
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf8'))
    if manifest['boundary_sha256']!=scope['boundary']['sha256']:raise ValueError('Boundary differs')
    for item in manifest['sources']:
        if digest(ROOT/item['local_path'])!=item['sha256']:raise ValueError('Raw asset hash mismatch')
    for item in manifest['artifacts']:
        if digest(ROOT/item['path'])!=item['sha256']:raise ValueError('Output artifact hash mismatch')
    summaries=[]
    for artifact in manifest['artifacts']:
        if not artifact['path'].endswith('.tif'):continue
        key=artifact['year'] if kind=='et' else artifact['period_start'];field='year' if kind=='et' else 'period_start'
        records=[r for r in manifest['records'] if r[field]==key];basin=next(r for r in records if r['zone_id']=='ili-balkhash-full-basin');zones=[r for r in records if r is not basin]
        if len(zones)!=193 or len({r['zone_id'] for r in zones})!=193:raise ValueError('Not193 unique zones')
        if sum(r['grid_pixels'] for r in zones)!=basin['grid_pixels']:raise ValueError('Grid count mismatch')
        with rasterio.open(ROOT/artifact['path']) as src:
            data=src.read();valid=data[0]!=src.nodata
            if kind=='et':
                if np.any((data[:2,valid]<0)|(data[:2,valid]>6550)) or np.any((data[2,valid]<0)|(data[2,valid]>100)):raise ValueError('Physical/annual QC valid range violated')
                if int(valid.sum())!=basin['valid_pixels'] or sum(r['valid_pixels'] for r in zones)!=basin['valid_pixels']:raise ValueError('Valid pixel count mismatch')
                summaries.append(dict(year=key,valid_pixels=int(valid.sum()),valid_fraction=basin['valid_fraction'],min_et=float(data[0,valid].min()),max_et=float(data[0,valid].max()),pet_less_than_et_pixels=int(((data[1]<data[0])&valid).sum())))
            else:
                allowed=[0,1,11,25,37,39,50,100,200,254,255,65535]
                if not np.isin(data[0],allowed).all() or np.any(data[1,valid]>255):raise ValueError('Unexpected snow source code')
                if int(valid.sum())!=basin['source_footprint_pixels'] or sum(r['source_footprint_pixels'] for r in zones)!=basin['source_footprint_pixels']:raise ValueError('Footprint count mismatch')
                observed=int(np.isin(data[0],[25,200]).sum())
                if observed!=basin['observed_land_pixels'] or sum(r['observed_land_pixels'] for r in zones)!=observed:raise ValueError('Snow observability mismatch')
                summaries.append(dict(period_start=key,footprint_fraction=basin['source_footprint_pixels']/basin['grid_pixels'],observed_land_fraction=observed/basin['grid_pixels'],chronology_255_valid_pixels=int(((data[1]==255)&valid).sum())))
    expected=26 if kind=='et' else 46
    if len(summaries)!=expected:raise ValueError('Incomplete temporal outputs')
    report=dict(verified=True,dataset=manifest['dataset'],manifest_sha256=digest(folder/'manifest.json'),source_assets=len(manifest['sources']),source_bytes=sum(s['bytes'] for s in manifest['sources']),temporal_outputs=len(summaries),zones_per_period=193,periods=summaries)
    save(folder/'verification.json',report);print(json.dumps({k:v for k,v in report.items() if k!='periods'}))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('kind',choices=['et','snow']);verify(parser.parse_args().kind)
