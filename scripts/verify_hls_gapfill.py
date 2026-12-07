"""Independently check spatial totals, immutable baseline pixels and scene attribution."""
from pathlib import Path
import json
import sys
import numpy as np
import rasterio
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.build_basin_water_indices import summarize
from scripts.ingest_basin_geoai_context import digest


def main(*,folder=None,scope_manifest=None):
    folder=Path(folder).resolve() if folder is not None else ROOT/'output/basin-coverage/continuation-20261118/hls-gapfill'
    data=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    from scripts.basin_analysis_scope import load_analysis_scope
    scope=load_analysis_scope(scope_manifest)
    if data.get('scope_id',scope['scope_id'])!=scope['scope_id'] or data['boundary_sha256']!=scope['boundary_sha256'] or data['zones_sha256']!=digest(scope['zones_path']):raise ValueError('Verification scope differs')
    if digest(ROOT/data['baseline_manifest']['path'])!=data['baseline_manifest']['sha256']:raise ValueError('Baseline manifest changed')
    baseline=json.loads((ROOT/data['baseline_manifest']['path']).read_text(encoding='utf8'))
    def raster(proofs,role):
        proof=next(a for a in proofs if a.get('role')==role);p=ROOT/proof['path']
        if digest(p)!=proof['sha256']:raise ValueError('Raster checksum mismatch')
        with rasterio.open(p) as src:return src.read(1),src.transform,src.nodata
    old,oldgrid,oldnodata=raster(baseline['artifacts'],'mndwi')
    new,grid,nodata=raster(data['artifacts'],'mndwi')
    indices,_,_=raster(data['artifacts'],'scene-index')
    footprint,_,_=raster(data['artifacts'],'source-footprint')
    if old.shape!=new.shape or oldgrid!=grid:raise ValueError('Revision grid mismatch')
    oldvalid=np.isfinite(old)&(old!=oldnodata);valid=np.isfinite(new)&(new!=nodata)
    if not np.array_equal(old[oldvalid],new[oldvalid]):raise ValueError('Original observed values changed')
    if not np.array_equal(valid,indices>0):raise ValueError('Scene attribution missing or spurious')
    gained=valid&~oldvalid
    if np.any(indices[gained]<=baseline['selected_scenes']):raise ValueError('New cells falsely attributed to old scenes')
    if int(indices.max())>baseline['selected_scenes']+data['additional_scene_count']:raise ValueError('Unknown scene index')
    zones=scope['zones']
    project=Transformer.from_crs(4326,6933,always_xy=True).transform
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1)for i,f in enumerate(zones)],out_shape=new.shape,transform=grid,dtype='uint16')
    actual=summarize(np.where(valid,new,np.nan),footprint>0,labels,scope['zone_ids'],aggregate_id=scope['aggregate_id'])
    if actual!=data['records']:raise ValueError('Published zone statistics differ from raster')
    added=data['scene_ledger'][baseline['selected_scenes']:]
    if sum(r['contributed_grid_pixels']for r in added)!=int(gained.sum()):raise ValueError('Scene gain totals differ')
    for row in added:
        if int((indices==row['scene_index']).sum())!=row['contributed_grid_pixels']:raise ValueError('Per-scene attribution differs')
    result={'status':'VERIFIED','manifest_sha256':digest(folder/'manifest.json'),'zone_rows_exactly_compared':len(actual),
            'original_valid_pixels_bitwise_preserved':int(oldvalid.sum()),'added_valid_pixels':int(gained.sum()),
            'scene_attributions_verified':len(added),'valid_fraction':actual[0]['valid_fraction'],
            'zero_valid_zones':sum(r['valid_pixels']==0 for r in actual[1:])}
    (folder/'independent-verification.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--folder',type=Path);p.add_argument('--scope-manifest')
    args=p.parse_args();main(folder=args.folder,scope_manifest=args.scope_manifest)
