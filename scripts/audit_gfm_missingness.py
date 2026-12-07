"""Read-only native-cell audit of GFM zones with null sampled flood statistics.

Counts are scene-cell incidences, not distinct cells across acquisitions or area.
No network, reclassification, source mutation, or DWH ingestion.
"""
import json, hashlib, sys
from pathlib import Path
from collections import Counter
import numpy as np
import rasterio
from rasterio.features import geometry_mask, geometry_window
from rasterio.errors import WindowError
from shapely.geometry import shape, mapping, box
from shapely.ops import transform
from pyproj import Transformer

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_gfm_basin_context import screen, BANDS
BASE=ROOT/'output/basin-coverage/continuation-20261118'
FOLDER=BASE/'water-sources/gfm-june2024'
OUT=BASE/'gfm-missingness-audit'

def digest(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def classify_native(f,r,e,l,a):
    footprint,valid,flood,_=screen(f,r,e,l,a)
    def count(m):return int(m.sum())
    return {'footprint':count(footprint),'evaluable':count(valid),'flood':count(flood),
            'reference_nonzero':count(footprint&(r!=0)),
            'exclusion_nonzero':count(footprint&(e!=0)),
            'likelihood_invalid':count(footprint&(l>100)),
            'advisory_nonzero':count(footprint&(a!=0)),
            'advisory_classes':{str(k):int(v) for k,v in zip(*np.unique(a[footprint],return_counts=True))}}

def main():
    OUT.mkdir(exist_ok=True)
    manifest=FOLDER/'manifest.json';m=json.loads(manifest.read_text(encoding='utf8'))
    zonespath=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    assert digest(zonespath)==m['zones_sha256']
    zones={str(f['properties']['HYBAS_ID']):shape(f['geometry']) for f in json.loads(zonespath.read_text())['features']}
    index={}
    for source in m['sources']:
        assert digest(ROOT/source['path'])==source['sha256'], source['path']
        index.setdefault(source['item_id'],{})[source['band']]=source
    proof={'manifest_sha256':digest(manifest),'script_sha256':digest(__file__),'zones_sha256':digest(zonespath)}
    records=[]
    for old in m['records']:
        if old['evaluable_pixels']!=0:continue
        zid=old['zone_id'];p=OUT/(zid+'.json')
        if p.exists():
            saved=json.loads(p.read_text())
            if saved.get('input_proof')==proof:records.append(saved);continue
        row={'zone_id':zid,'input_proof':proof,'published_300m':old,'native_scene_windows':[]}
        counters=Counter();advisory=Counter();geoms={}
        for item,bands in index.items():
            srcpath=ROOT/bands[BANDS[0]]['path']
            with rasterio.open(srcpath) as src:
                crs=str(src.crs)
                if crs not in geoms:geoms[crs]=transform(Transformer.from_crs(4326,src.crs,always_xy=True).transform,zones[zid])
                geom=geoms[crs]
                if not geom.intersects(box(*src.bounds)):continue
                try:window=geometry_window(src,[mapping(geom)])
                except WindowError:continue
                inside=geometry_mask([mapping(geom)],out_shape=(int(window.height),int(window.width)),transform=src.window_transform(window),invert=True)
                n=int(inside.sum())
                if not n:continue
                f=src.read(1,window=window)[inside];grid=(src.crs,src.transform,src.width,src.height)
            arrays=[f]
            if np.any(f!=255):
                for band in BANDS[1:]:
                    with rasterio.open(ROOT/bands[band]['path']) as src:
                        assert (src.crs,src.transform,src.width,src.height)==grid
                        arrays.append(src.read(1,window=window)[inside])
                stats=classify_native(*arrays)
            else:stats=classify_native(f,*[np.full(f.shape,255,dtype='uint8') for _ in range(4)])
            entry={'item_id':item,'datetime':bands[BANDS[0]]['datetime'],'window':[int(window.col_off),int(window.row_off),int(window.width),int(window.height)],'native_zone_cell_count':n,**stats}
            row['native_scene_windows'].append(entry)
            counters.update({k:v for k,v in stats.items() if k!='advisory_classes'});advisory.update(stats['advisory_classes'])
        row['scene_cell_totals']=dict(counters);row['advisory_class_scene_cell_totals']=dict(advisory)
        row['intersecting_native_scene_windows']=len(row['native_scene_windows'])
        row['evaluable_scene_count']=sum(r['evaluable']>0 for r in row['native_scene_windows'])
        row['classification']=('NATIVE_VALID_CELLS_MISSED_BY_300M_SAMPLING' if counters['evaluable'] else 'ALL_NATIVE_FOOTPRINT_CELLS_REJECTED_BY_QA' if counters['footprint'] else 'NO_NONNODATA_NATIVE_FLOOD_FOOTPRINT' if row['native_scene_windows'] else 'NO_NATIVE_TILE_INTERSECTION')
        p.write_text(json.dumps(row,indent=2),encoding='utf8');records.append(row)
        print(zid,row['classification'],dict(counters),flush=True)
    result={'status':'VERIFIED_NATIVE_CACHE_AUDIT','period_start':m['period_start'],'period_end':m['period_end'],'input_proof':proof,'native_sources_sha_verified':len(m['sources']),'zones':records,'classification_counts':dict(Counter(r['classification'] for r in records)),
            'limitations':['Scene-cell counts repeat native cells across dates and overlapping scene tiles; they are not unique area or coverage fractions.','QA predicates overlap; individual reason totals cannot be added as disjoint exclusions.','Nodata flood pixels are product missingness, not proof of no satellite acquisition.','Native valid cell presence only proposes a separately labelled supplement; no aggregate or DWH values modified.']}
    (OUT/'audit.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(result['classification_counts']))

if __name__=='__main__':main()
