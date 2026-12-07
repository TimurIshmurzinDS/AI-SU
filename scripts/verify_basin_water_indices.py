"""Verify archived sources, derived rasters and scene attribution without network."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import rasterio

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import digest,save

def verify(dataset):
    folder=ROOT/'output/basin-coverage/geoai-20261117/water-indices'/dataset
    path=folder/'manifest.json';m=json.loads(path.read_text(encoding='utf8'))
    for artifact in m['sources']+m['artifacts']:
        source=(ROOT/artifact['path']).resolve()
        if not source.is_relative_to(ROOT) or digest(source)!=artifact['sha256']:
            raise ValueError('Artifact checksum or location mismatch')
    assert len(m['records'])==194 and len({r['zone_id'] for r in m['records']})==194
    with rasterio.open(folder/'mndwi-basin-300m.tif') as src:
        values=src.read(1);grid=src.transform;crs=str(src.crs)
    with rasterio.open(folder/'scene-index-basin-300m.tif') as src:
        indices=src.read(1);assert src.transform==grid
    with rasterio.open(folder/'source-footprint-basin-300m.tif') as src:
        footprint=src.read(1);assert src.transform==grid
    valid=values!=-9999
    assert np.array_equal(valid,indices>0)
    assert np.all(footprint[valid]==1) and np.all(np.isfinite(values[valid]))
    assert np.all(np.abs(values[valid])<=1) and indices.max()<=m['selected_scenes']
    basin=m['records'][0]
    assert valid.sum()==basin['valid_pixels']==sum(r['valid_pixels'] for r in m['records'][1:])
    assert footprint.sum()==basin['source_footprint_pixels']
    for scene in m['scene_ledger']:
        assert int((indices==scene['scene_index']).sum())==scene['contributed_grid_pixels']
    receipt={'status':'VERIFIED','manifest_sha256':digest(path),
        'native_archives_verified':len(m['sources']),
        'archive_bytes':sum(s['bytes'] for s in m['sources']),
        'artifacts_verified':len(m['artifacts']),'zones':193,'records':194,
        'analysis_crs':crs,'shape':list(values.shape),
        'source_footprint_fraction':basin['source_footprint_fraction'],
        'valid_fraction':basin['valid_fraction'],
        'zones_with_any_valid':sum(r['valid_pixels']>0 for r in m['records'][1:]),
        'zones_with_full_source_footprint':sum(r['source_footprint_fraction']==1 for r in m['records'][1:]),
        'scene_index_contribution_counts_verified':True,'finite_index_range_verified':True}
    save(folder/'verification.json',receipt)
    return receipt

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',choices=['hls','landsat'],required=True)
    print(json.dumps(verify(parser.parse_args().dataset)))
