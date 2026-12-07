"""Inspect remaining catalog scenes intersecting zones still empty after initial gap filling."""
from pathlib import Path
import json
import sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import rasterio
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform,unary_union

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import build_basin_water_indices as w
from scripts.ingest_basin_geoai_context import digest


def main():
    folder=ROOT/'output/basin-coverage/continuation-20261118/hls-gapfill'
    old=ROOT/'output/basin-coverage/geoai-20261117/water-indices/hls'
    read=lambda p:json.loads(p.read_text(encoding='utf8'))
    current=read(folder/'manifest.json');empty={r['zone_id']for r in current['records'][1:]if not r['valid_pixels']}
    zones=sorted(read(ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson')['features'],key=lambda f:str(f['properties']['HYBAS_ID']))
    target=unary_union([shape(f['geometry'])for f in zones if str(f['properties']['HYBAS_ID'])in empty])
    used={r['id']for r in read(folder/'candidate-scenes.json')+read(old/'selected-scenes.json')}
    items=[i for i in read(old/'catalog.json')['features']if i['id']not in used and shape(i['geometry']).intersects(target)]
    with rasterio.open(old/'mndwi-basin-300m.tif')as src:dims=src.shape;grid=src.transform
    project=Transformer.from_crs(4326,6933,always_xy=True).transform
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1)for i,f in enumerate(zones)],out_shape=dims,transform=grid,dtype='uint16')
    priority=np.isin(labels,[i+1 for i,f in enumerate(zones)if str(f['properties']['HYBAS_ID'])in empty]).ravel()
    w.STORE=folder/'native-sources';baseline_sha=digest(old/'manifest.json')
    def inspect(item):
        path,proof=w.download_asset(item,'Fmask','hls')
        qa=w.native_sample(path,dims,grid,True)
        good=(qa>=0)&(qa!=255)&((qa&31)==0)&(((qa>>6)&3)<2)&(labels>0)
        indices=np.flatnonzero(good.ravel()).astype('int32');cache=folder/'qa-index-cache'/(item['id']+'.npz')
        np.savez_compressed(cache,indices=indices,source_sha=proof['sha256'],baseline_sha=baseline_sha)
        return {'item_id':item['id'],'priority_eligible_pixels':int(priority[indices].sum()),'source':proof}
    ledger=[];out=folder/'targeted-qa';out.mkdir(exist_ok=True)
    (out/'candidate-scenes.json').write_text(json.dumps(items),encoding='utf8')
    with ThreadPoolExecutor(3)as pool:
        for row in pool.map(inspect,items):
            ledger.append(row)
            (out/'source-ledger.json').write_text(json.dumps(ledger,indent=2),encoding='utf8')
            print(json.dumps({'checked':len(ledger),'total':len(items),'priority_eligible_pixels':row['priority_eligible_pixels']}),flush=True)
    useful={r['item_id']for r in ledger if r['priority_eligible_pixels']>0}
    (out/'useful-scenes.json').write_text(json.dumps([i for i in items if i['id']in useful]),encoding='utf8')
    (out/'receipt.json').write_text(json.dumps({'status':'VERIFIED','empty_zone_ids':sorted(empty),'candidate_count':len(items),'useful_candidates':len(useful),'source_catalog_sha256':digest(old/'catalog.json'),'initial_manifest_sha256':digest(folder/'manifest.json')},indent=2),encoding='utf8')


if __name__=='__main__':main()
