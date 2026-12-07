"""Check GFM monthly counts against acquisition history and published zone summaries."""
from pathlib import Path
import json
import sys
from collections import defaultdict
import numpy as np
import rasterio
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest
from scripts.build_gfm_basin_context import summarize_zone


def main(folder=None,output=None,scope_manifest=None):
    folder=Path(folder or ROOT/'output/basin-coverage/continuation-20261118/water-sources/gfm-june2024')
    data=json.loads((folder/'manifest.json').read_text(encoding='utf8'));arrays=[]
    for role in ('source-footprint-count','evaluable-count','flood-detection-count','advisory-flagged-count'):
        proof=next(a for a in data['artifacts']if a.get('role')==role);p=ROOT/proof['path']
        if digest(p)!=proof['sha256']:raise ValueError('Count raster changed')
        with rasterio.open(p)as src:arrays.append(src.read(1));grid=src.transform
    from scripts.basin_analysis_scope import load_analysis_scope
    scope=load_analysis_scope(scope_manifest);zones=scope['zones']
    if data['boundary_sha256']!=scope['boundary_sha256'] or data['zones_sha256']!=digest(scope['zones_path']):raise ValueError('Scope fingerprint mismatch')
    project=Transformer.from_crs(4326,6933,always_xy=True).transform
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1)for i,f in enumerate(zones)],out_shape=arrays[0].shape,transform=grid,dtype='uint16')
    footprint,valid,flood,advisory=[a[labels>0]for a in arrays]
    if np.any(flood>valid) or np.any(valid>footprint) or np.any(advisory>footprint) or np.any(footprint>data['acquisitions']):raise ValueError('Acquisition counts inconsistent')
    if any(np.any(a[labels==0]!=65535)for a in arrays):raise ValueError('Outside basin must be nodata')
    actual=[summarize_zone(identifier,labels>0 if i is None else labels==i,*arrays)for i,identifier in [(None,scope['aggregate_id'])]+[(i+1,identifier)for i,identifier in enumerate(scope['zone_ids'])]]
    if actual!=data['records']:raise ValueError('Zone summaries differ from rasters')
    history=json.loads((folder/'acquisition-statistics.json').read_text(encoding='utf8'));groups=defaultdict(list)
    for row in history:groups[row['zone_id']].append(row)
    for row in actual:
        group=groups[row['zone_id']]
        if len(group)!=data['acquisitions'] or len({r['acquisition_datetime']for r in group})!=len(group):raise ValueError('Missing or repeated acquisition')
        for key in ('evaluable_acquisition_pixel_count','flood_acquisition_pixel_count'):
            if sum(r[key]for r in group)!=row[key]:raise ValueError('Monthly acquisition sums differ')
    result={'status':'VERIFIED','manifest_sha256':digest(folder/'manifest.json'),'monthly_zone_rows':len(actual),
            'acquisition_zone_rows':len(history),'acquisitions':data['acquisitions'],'never_evaluable_zones':sum(r['evaluable_pixels']==0 for r in actual[1:]),
            'basin_footprint_fraction':actual[0]['source_footprint_fraction'],'basin_evaluable_fraction':actual[0]['evaluable_fraction']}
    Path(output or folder/'independent-verification.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--folder',type=Path);p.add_argument('--output',type=Path);p.add_argument('--scope-manifest',type=Path);a=p.parse_args();main(a.folder,a.output,a.scope_manifest)
