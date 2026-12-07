"""Acquire the complete catalog-selected June2024 GFM basin archive, retaining quality bands."""
import json,hashlib,time,concurrent.futures
from pathlib import Path
import requests,rasterio
B=Path('output/basin-coverage/continuation-20261118/water-sources');OUT=B/'gfm-june2024'
BANDS=['ensemble_flood_extent','reference_water_mask','exclusion_mask','ensemble_likelihood','advisory_flags']

def reusable_sources(items,ledger,root=Path('.')):
 root=Path(root).resolve();selected={item['id']:item for item in items};result={}
 for proof in ledger:
  if proof['item_id'] not in selected or 'error' in proof:continue
  key=(proof['item_id'],proof['band']);item=selected[proof['item_id']]
  if key in result or proof['band'] not in item['assets'] or proof['source_url']!=item['assets'][proof['band']]['href']:raise ValueError('Reusable source identity changed')
  p=(root/proof['path']).resolve()
  if not p.is_relative_to(root) or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=proof['sha256']:raise ValueError('Reusable native source proof changed')
  result[key]=proof
 return result
def download(task):
 item,band=task;a=item['assets'][band];url=a['href'];p=OUT/'native'/item['id']/(band+'.tif');p.parent.mkdir(parents=True,exist_ok=True)
 for attempt in range(4):
  try:
   if not p.exists():
    with requests.get(url,stream=True,timeout=(20,90)) as r:
     r.raise_for_status()
     with p.with_suffix('.part').open('wb') as f:
      for chunk in r.iter_content(1024*1024):f.write(chunk)
    with rasterio.open(p.with_suffix('.part')) as d:
     if d.count!=1 or d.nodata!=255:raise ValueError('Unexpected raster schema')
    p.with_suffix('.part').replace(p)
   with rasterio.open(p) as d:meta={'crs':str(d.crs),'width':d.width,'height':d.height,'nodata':d.nodata,'resolution':list(d.res)}
   return {'item_id':item['id'],'datetime':item['properties']['datetime'],'band':band,'source_url':url,'path':p.as_posix(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size,**meta}
  except Exception as e:
   if attempt==3:return {'item_id':item['id'],'band':band,'source_url':url,'error':str(e)}
   time.sleep(2*(attempt+1))
def main(catalog=None,output=None,reuse_ledger=None):
 global OUT
 if output is not None:OUT=Path(output)
 OUT.mkdir(parents=True,exist_ok=True)
 if (OUT/'manifest.json').exists():raise ValueError('Cannot overwrite published GFM source ledger')
 items=json.loads(Path(catalog or B/'gfm-june2024-selected.json').read_text(encoding='utf8'))['features']
 reused=reusable_sources(items,json.loads(Path(reuse_ledger).read_text(encoding='utf8'))) if reuse_ledger else {}
 tasks=[(i,b) for i in items for b in BANDS if (i['id'],b) not in reused];results=list(reused.values())
 print(json.dumps({'reused_native_files':len(results),'missing_native_files':len(tasks)}),flush=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  for row in pool.map(download,tasks):
   results.append(row)
   if len(results)%50==0:
    (OUT/'download-progress.json').write_text(json.dumps({'completed':len(results),'expected':len(items)*len(BANDS),'failures':sum('error'in r for r in results)}));print('download',len(results),'/',len(items)*len(BANDS),flush=True)
 (OUT/'source-ledger.json').write_text(json.dumps(results,indent=2),encoding='utf8');print('finished',len(results),'failures',sum('error'in r for r in results),flush=True)
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--catalog',type=Path);p.add_argument('--output',type=Path);p.add_argument('--reuse-ledger',type=Path);a=p.parse_args();main(a.catalog,a.output,a.reuse_ledger)
