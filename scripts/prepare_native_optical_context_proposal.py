"""Independently verify eight native observations and prepare two supplementary rows."""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from shapely.geometry import shape, Polygon
from shapely.ops import transform

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest,validate
from scripts.build_basin_water_indices import mndwi,BANDS
from scripts.build_basin_geoai_rasters import save
OUT=ROOT/'output/basin-coverage/continuation-20261118/requirement-gap-audit/optical-native'


def main():
    manifest_path=OUT/'manifest.json';manifest=json.loads(manifest_path.read_text(encoding='utf8'))
    assert len(manifest['revision_proposals'])==1
    p=manifest['revision_proposals'][0]
    zones=json.loads((ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson').read_text(encoding='utf8'))
    zone=shape(next(f['geometry'] for f in zones['features'] if str(f['properties']['HYBAS_ID'])==p['zone_id']))
    zone=transform(Transformer.from_crs(4326,6933,always_xy=True).transform,zone)
    arrays={}
    with np.load(ROOT/p['artifact_path'],allow_pickle=False) as z:
        rr,cc=z['row'],z['col'];weights=z['overlap_m2'];values=z['mndwi']
        for s in p['sources']:
            assert digest(ROOT/s['path'])==s['sha256']
            with rasterio.open(ROOT/s['path']) as src:
                arrays[s['band']]=np.array([src.read(1,window=rasterio.windows.Window(int(c),int(r),1,1))[0,0] for r,c in zip(rr,cc)])
                affine=src.transform;crs=src.crs
        recalculated,valid=mndwi(p['dataset'],*[arrays[b] for b in BANDS[p['dataset']]])
        assert valid.all() and np.array_equal(values,recalculated)
        project=Transformer.from_crs(crs,6933,always_xy=True).transform
        checked=[]
        for r,c in zip(rr,cc):
            cell=Polygon([affine*(c,r),affine*(c+1,r),affine*(c+1,r+1),affine*(c,r+1)])
            checked.append(transform(project,cell).intersection(zone).area)
        assert np.allclose(weights,checked,rtol=1e-10,atol=1e-6)
        assert np.isclose(np.average(values,weights=weights),p['mndwi_area_weighted_mean'])
        assert np.isclose(weights.sum()/zone.area,p['valid_area_fraction_of_zone'])
    assert digest(ROOT/p['raster_path'])==p['raster_sha256']
    with rasterio.open(ROOT/p['raster_path']) as src:
        a=src.read();good=a[0]!=src.nodata
        assert good.sum()==8 and np.allclose(np.sort(a[1][good]),np.sort(weights),rtol=1e-6)
        assert np.allclose(np.sort(a[0][good]),np.sort(values))
    boundary_sha=digest(ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson')
    metadata={'dataset_label':'Landsat native valid sample (8 pixels; 0.02921% of zone)',
              'period_start':'2024-09-03','period_end':'2024-09-03','display_on_map':True,
              'measurement_basis':'EXACT_NATIVE_PIXEL_ZONE_INTERSECTION_WEIGHTED_SAMPLE',
              'resolution_m':30,'native_pixel_count':8,'valid_area_m2':p['valid_area_m2'],
              'zone_area_m2':zone.area,'valid_area_fraction':p['valid_area_fraction_of_zone'],
              'item_id':p['item_id'],'source_manifest_path':manifest_path.relative_to(ROOT).as_posix(),
              'source_manifest_sha256':digest(manifest_path),'boundary_sha256':boundary_sha,
              'native_sources':p['sources'],'qa_policy':'Identical strict Landsat policy to original product; all eight pixels independently rechecked against five native bands.',
              'weights_path':p['artifact_path'],'weights_sha256':p['artifact_sha256'],
              'limitations':['Only 0.02921% of zone; not representative whole-zone mean or filled-zone coverage.','Supplementary sample; does not replace original300m MNDWI or its NULL.','Not water classification, surface-water area, discharge or volume.']}
    asset={'asset_id':'asset_'+p['raster_sha256'][:32],'path':p['raster_path'],'sha256':p['raster_sha256'],
           'source_url':'https://planetarycomputer.microsoft.com/api/stac/v1/collections/landsat-c2-l2/items/'+p['item_id'],'metadata':metadata}
    payload={'scope_id':'ili-balkhash-connected-v1','boundary_sha256':boundary_sha,
             'source_manifests':manifest['source_manifests']+[{'path':manifest_path.relative_to(ROOT).as_posix(),'sha256':digest(manifest_path)}],
             'assets':[asset],'records':[]}
    for metric,value,unit in [('native_valid_sample_mndwi',p['mndwi_area_weighted_mean'],'dimensionless'),('native_valid_area_fraction',p['valid_area_fraction_of_zone'],'fraction')]:
        payload['records'].append({'reference_feature_id':'HydroBASINS:'+p['zone_id'],'asset_id':asset['asset_id'],'metric':metric,'value_numeric':value,'unit':unit,'metadata':metadata})
    validate(payload,ROOT)
    save(OUT/'context-proposal.json',payload)
    save(OUT/'weights-verification.json',{'status':'PASS','applied':False,'native_pixels':8,'assets':1,'context_rows':2,
        'manifest_sha256':digest(manifest_path),'proposal_sha256':digest(OUT/'context-proposal.json'),
        'checks':['All five native band SHA256 matched','Independent strict QA and MNDWI recomputation equal','Independent scalar native-cell intersection weights equal','Float32 two-band GeoTIFF matches full precision weights within1e-6relative','Existing context payload validator passed'],
        'valid_area_m2':float(weights.sum()),'weighted_mndwi':float(np.average(values,weights=weights)),
        'valid_area_fraction':float(weights.sum()/zone.area)})
    print('PASS:1asset2rows; eight strict-QA native pixels independently verified; no DWH writes')


if __name__=='__main__':main()
