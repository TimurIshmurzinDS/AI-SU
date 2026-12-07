"""Read-only exact native-pixel audit of four empty published MNDWI zones."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.windows import Window
from pyproj import Transformer
import shapely
from shapely.geometry import shape, mapping, box
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_basin_water_indices import mndwi, BANDS
from scripts.build_basin_geoai_rasters import digest, save

OUT = ROOT / 'output/basin-coverage/continuation-20261118/requirement-gap-audit/optical-native'
IDS = {'4070212600', '4070222090', '4070223160', '4070223170'}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    zonepath = ROOT / 'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    zones = {str(f['properties']['HYBAS_ID']): shape(f['geometry']) for f in json.loads(zonepath.read_text(encoding='utf8'))['features'] if str(f['properties']['HYBAS_ID']) in IDS}
    area_project = Transformer.from_crs(4326, 6933, always_xy=True).transform
    zoneareas = {z: transform(area_project, g) for z, g in zones.items()}
    paths = [ROOT / 'output/basin-coverage/geoai-20261117/water-indices/hls/manifest.json',
             ROOT / 'output/basin-coverage/continuation-20261118/hls-gapfill/manifest.json',
             ROOT / 'output/basin-coverage/geoai-20261117/water-indices/landsat/manifest.json']
    groups = defaultdict(dict)
    for path in paths:
        manifest = json.loads(path.read_text(encoding='utf8'))
        dataset = 'landsat' if manifest['dataset'] == 'landsat-c2-l2' else 'hls'
        for source in manifest['sources']:
            groups[(dataset, source['item_id'])][source['band']] = source
    records, used, proposals = [], {}, {}
    for (dataset, item), sources in sorted(groups.items()):
        qa_band = 'Fmask' if dataset == 'hls' else 'qa_pixel'
        qa_source = sources[qa_band]
        with rasterio.open(ROOT / qa_source['path']) as reference:
            for zid, zone in zones.items():
                native_zone = transform(Transformer.from_crs(4326, reference.crs, always_xy=True).transform, zone)
                if not native_zone.intersects(box(*reference.bounds)):
                    continue
                w = rasterio.windows.from_bounds(*native_zone.bounds, reference.transform)
                r0, c0 = max(0, int(np.floor(w.row_off))), max(0, int(np.floor(w.col_off)))
                r1, c1 = min(reference.height, int(np.ceil(w.row_off+w.height))), min(reference.width, int(np.ceil(w.col_off+w.width)))
                if r1 <= r0 or c1 <= c0:
                    continue
                window = Window(c0, r0, c1-c0, r1-r0)
                affine = reference.window_transform(window)
                touched = rasterize([(mapping(native_zone), 1)], out_shape=(r1-r0, c1-c0), transform=affine, all_touched=True, dtype='uint8') > 0
                rr, cc = np.where(touched)
                x0, y0 = affine * (cc, rr)
                x1, y1 = affine * (cc+1, rr+1)
                coords = np.stack([np.stack([x0,y0],-1),np.stack([x1,y0],-1),np.stack([x1,y1],-1),np.stack([x0,y1],-1),np.stack([x0,y0],-1)],1)
                tx = Transformer.from_crs(reference.crs, 6933, always_xy=True)
                xx, yy = tx.transform(coords[:,:,0], coords[:,:,1])
                polygons = shapely.polygons(np.stack([xx,yy],-1))
                weights = shapely.area(shapely.intersection(polygons, zoneareas[zid]))
                active = weights > 0
                rr,cc,weights = rr[active],cc[active],weights[active]
                arrays = {}
                for band, source in sources.items():
                    with rasterio.open(ROOT/source['path']) as src:
                        if src.crs != reference.crs or src.transform != reference.transform or src.shape != reference.shape:
                            raise ValueError('Native band grid mismatch')
                        arrays[band] = src.read(1, window=window)[rr,cc].astype('int32')
                    used[source['path']] = source
                qa = arrays[qa_band]
                reasons = {'fill_qa': qa == (255 if dataset == 'hls' else 1)}
                if dataset == 'hls':
                    reasons.update(cloud_shadow_snow_adjacency=(qa&31)!=0, medium_high_aerosol=((qa>>6)&3)>=2)
                    eligible=(qa!=255)&((qa&31)==0)&(((qa>>6)&3)<2)
                else:
                    reasons.update(fill_cloud_shadow_snow=(qa&63)!=0)
                    for shift in [8,10,12,14]: reasons['confidence_bits_'+str(shift)]=((qa>>shift)&3)>=2
                    aerosol=arrays['qa_aerosol'];sat=arrays['qa_radsat']
                    reasons.update(aerosol_fill=(aerosol&1)!=0,aerosol_invalid=(aerosol&2)==0,aerosol_interpolated=(aerosol&32)!=0,medium_high_aerosol=((aerosol>>6)&3)>=2,saturation_terrain=(sat&((1<<2)|(1<<5)|(1<<11)))!=0)
                    eligible=~np.logical_or.reduce(list(reasons.values()))
                complete=all(b in arrays for b in BANDS[dataset])
                rec={'dataset':dataset,'item_id':item,'zone_id':zid,'complete_spectral_bands':complete,
                     'native_intersecting_pixels':len(weights),'covered_area_m2':float(weights.sum()),
                     'zone_area_m2':zoneareas[zid].area,'qa_eligible_area_m2':float(weights[eligible].sum()),
                     'qa_rejection_area_m2_nonexclusive':{k:float(weights[v].sum()) for k,v in reasons.items()}}
                if complete:
                    index, valid=mndwi(dataset,*[arrays[b] for b in BANDS[dataset]])
                    g,s=arrays[BANDS[dataset][0]],arrays[BANDS[dataset][1]]
                    present=((g>0)&(s>0)) if dataset=='landsat' else ((g!=-9999)&(s!=-9999))
                    validarea=float(weights[valid].sum())
                    rec.update(valid_native_pixels=int(valid.sum()),valid_area_m2=validarea,
                               spectral_nonfill_area_m2=float(weights[present].sum()),
                               qa_pass_but_spectral_rejected_area_m2=float(weights[eligible&~valid].sum()),
                               valid_area_fraction_of_zone=validarea/zoneareas[zid].area,
                               mndwi_area_weighted_mean=float(np.average(index[valid],weights=weights[valid])) if validarea else None)
                    if validarea:
                        key=(dataset,zid)
                        if key not in proposals or validarea>proposals[key]['valid_area_m2']:
                            target=OUT/f'{dataset}-{zid}-best-native.npz'
                            np.savez_compressed(target,row=rr[valid]+r0,col=cc[valid]+c0,mndwi=index[valid],overlap_m2=weights[valid],native_transform=np.array(reference.transform),native_crs=str(reference.crs))
                            raster=target.with_suffix('.tif')
                            pixels=np.full((2,r1-r0,c1-c0),-9999,dtype='float32')
                            pixels[0,rr[valid],cc[valid]]=index[valid]
                            pixels[1,rr[valid],cc[valid]]=weights[valid]
                            with rasterio.open(raster,'w',driver='GTiff',width=c1-c0,height=r1-r0,count=2,dtype='float32',crs=reference.crs,transform=affine,nodata=-9999,compress='deflate') as dst:
                                dst.write(pixels);dst.set_band_description(1,'QA-valid native MNDWI');dst.set_band_description(2,'Exact zone overlap area m2 EPSG6933')
                            proposals[key]=dict(rec,artifact_path=target.relative_to(ROOT).as_posix(),artifact_sha256=digest(target),raster_path=raster.relative_to(ROOT).as_posix(),raster_sha256=digest(raster),sources=list(sources.values()))
                records.append(rec)
        if records and len(records)%25==0: print(json.dumps({'scenes_examined':item,'records':len(records)}),flush=True)
    for path, source in used.items():
        if digest(ROOT/path)!=source['sha256']:raise ValueError('Native source SHA mismatch: '+path)
    save(OUT/'manifest.json',{'status':'NATIVE_INTERSECTION_AUDIT_COMPLETE','period_start':'2024-06-01','period_end':'2024-09-30',
        'zones_sha256':digest(zonepath),'source_manifests':[{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)} for p in paths],
        'method':'Exact native30m pixel polygons projected to equal-area EPSG6933 and intersected with reviewed zone. Existing strict QA unchanged. No nearest sample extrapolation.',
        'source_hashes_verified':len(used),'records':records,'revision_proposals':list(proposals.values()),
        'limitations':['Proposals select single scene with maximum QA-valid overlap area independently for each dataset and zone; no mixing duplicate observation areas.','QA reason areas overlap and must not be summed.','No DWH writes; prior mosaics and receipts unchanged.']})
    print(json.dumps({'records':len(records),'proposals':len(proposals),'verified_sources':len(used)}))


if __name__ == '__main__':main()
