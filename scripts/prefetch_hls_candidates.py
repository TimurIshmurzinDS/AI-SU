"""Fetch queued spectral bands concurrently into isolated files; publish atomically."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
import numpy as np
import rasterio

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import build_basin_water_indices as w
from scripts.ingest_basin_geoai_context import digest


def main():
    folder=ROOT/'output/basin-coverage/continuation-20261118/hls-gapfill';read=lambda p:json.loads(p.read_text(encoding='utf8'))
    done={r['item_id']for r in read(folder/'scene-ledger.json')};items=read(folder/'candidate-scenes.json')
    with rasterio.open(ROOT/'output/basin-coverage/geoai-20261117/water-indices/hls/mndwi-basin-300m.tif')as src:missing=src.read(1).ravel()==src.nodata
    cached={}
    for item in items:
        with np.load(folder/'qa-index-cache'/(item['id']+'.npz'))as z:cached[item['id']]=z['indices']
    for identifier in done:missing[cached[identifier]]=False
    ranked=sorted([i for i in items if i['id']not in done and missing[cached[i['id']]].any()],key=lambda i:(-int(missing[cached[i['id']]].sum()),i['id']))
    # Leave the near-term queue to the running compositor, avoiding contention.
    selected={i['id']:i for i in ranked[20:]+read(folder/'targeted-qa/useful-scenes.json')}
    out=folder/'prefetch';out.mkdir(exist_ok=True)
    (out/'plan.json').write_text(json.dumps({'ids':list(selected),'reason':'Remaining QA-positive candidates excluding20 nearest choices, plus targeted empty-zone candidates; final compositor still applies strict reflectance QA'},indent=2),encoding='utf8')
    w.STORE=out/'staging';target=folder/'native-sources/hls'
    def fetch(task):
        item,band=task;dest=target/item['id']/(band+'.tif');destproof=dest.with_suffix('.source.json')
        if dest.exists() and destproof.exists():return {'item_id':item['id'],'band':band,'status':'ALREADY_ACQUIRED'}
        path,proof=w.download_asset(item,band,'hls');dest.parent.mkdir(parents=True,exist_ok=True)
        try:os.link(path,dest)
        except FileExistsError:
            if digest(dest)!=proof['sha256']:raise ValueError('Existing spectral source content differs')
        proof={**proof,'path':dest.relative_to(ROOT).as_posix()};ready=path.with_suffix('.publish.json');ready.write_text(json.dumps(proof,indent=2),encoding='utf8')
        try:os.link(ready,destproof)
        except FileExistsError:
            old=read(destproof)
            if old['sha256']!=proof['sha256'] or old['source_url']!=proof['source_url']:raise ValueError('Existing spectral proof differs')
        return {'item_id':item['id'],'band':band,'status':'VERIFIED','sha256':proof['sha256']}
    results=[];tasks=[(i,b)for i in selected.values()for b in ('B03','B11')]
    with ThreadPoolExecutor(6)as pool:
        for row in pool.map(fetch,tasks):
            results.append(row)
            (out/'receipt.json').write_text(json.dumps(results,indent=2),encoding='utf8')
            if len(results)%10==0:print(json.dumps({'completed':len(results),'total':len(tasks)}),flush=True)
    print(json.dumps({'status':'VERIFIED','bands':len(results)}),flush=True)


if __name__=='__main__':main()
