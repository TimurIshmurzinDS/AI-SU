"""Build sampled equal-area GFM context; retain explicit missingness and quality masks."""
import json,math,hashlib
from pathlib import Path
from collections import defaultdict
import numpy as np,rasterio
from rasterio.warp import reproject,Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry import shape,mapping
from shapely.ops import transform,unary_union
from pyproj import Transformer
B=Path('output/basin-coverage/continuation-20261118/water-sources');O=B/'gfm-june2024'
BANDS=['ensemble_flood_extent','reference_water_mask','exclusion_mask','ensemble_likelihood','advisory_flags']
def digest(p):
 with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def screen(flood,reference,exclusion,likelihood,advisory):
 footprint=flood!=255
 valid=footprint&(reference==0)&(exclusion==0)&(likelihood<=100)&(advisory==0)
 return footprint,valid,valid&(flood==1),footprint&(advisory>0)&(advisory<255)
def summarize_zone(identifier,inside,footprint,valid,flood,advisory):
 total=int(inside.sum());n=int(((valid>0)&inside).sum());nf=int(((flood>0)&inside).sum())
 return {'zone_id':identifier,'grid_pixels':total,'evaluable_pixels':n,'flood_any_pixels':nf,'source_footprint_fraction':float(((footprint>0)&inside).sum()/total)if total else None,'evaluable_fraction':n/total if total else None,'flood_any_area_km2_sampled':nf*.09 if n else None,'flood_fraction_of_evaluable':nf/n if n else None,'advisory_flagged_fraction':float(((advisory>0)&inside).sum()/total)if total else None,'evaluable_acquisition_pixel_count':int(valid[inside].sum()),'flood_acquisition_pixel_count':int(flood[inside].sum())}
def main(catalog=None,output=None,period_start='2024-06-01',period_end='2024-06-30',identity_namespace=None,scope_manifest=None):
 global O
 if output is not None:O=Path(output)
 import sys
 root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root))
 from scripts.basin_analysis_scope import load_analysis_scope
 if scope_manifest is not None and (output is None or O.resolve().is_relative_to((root/B).resolve()) or (O/'manifest.json').exists()):raise ValueError('New GFM scope requires unpublished isolated output')
 scope=load_analysis_scope(scope_manifest);boundary=scope['boundary_path'];zonespath=scope['zones_path'];basin=scope['basin'];zones=scope['zones'];ids=scope['zone_ids']
 project=Transformer.from_crs(4326,6933,always_xy=True).transform;profile=scope['profile'];tr=profile['transform'];dims=(profile['height'],profile['width'])
 labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1)for i,f in enumerate(zones)],out_shape=dims,transform=tr,dtype='uint16')
 sources=json.loads((O/'source-ledger.json').read_text(encoding='utf8'));items=json.loads(Path(catalog or B/'gfm-june2024-selected.json').read_text(encoding='utf8'))['features'];expected={(f['id'],b)for f in items for b in BANDS};assert len(sources)==len(expected)and not any('error'in r for r in sources);assert {(r['item_id'],r['band'])for r in sources}==expected
 indexed={}
 for row in sources:
  assert digest(row['path'])==row['sha256'];indexed[(row['item_id'],row['band'])]=row
 groups=defaultdict(list)
 for item in items:groups[item['properties']['datetime']].append(item)
 counts=[np.zeros(dims,dtype='uint16')for _ in range(4)];acquisition_stats=[]
 for number,(when,group)in enumerate(sorted(groups.items())):
  masks=[np.zeros(dims,dtype=bool)for _ in range(4)]
  for item in group:
   arrays=[]
   for band in BANDS:
    arr=np.full(dims,255,dtype='uint8')
    # Read the native categorical band explicitly: averaged overviews must never
    # turn exclusion/advisory classes into apparently valid samples.
    with rasterio.open(indexed[(item['id'],band)]['path'])as src:reproject(src.read(1),arr,src_transform=src.transform,src_crs=src.crs,src_nodata=255,dst_transform=tr,dst_crs='EPSG:6933',dst_nodata=255,resampling=Resampling.nearest,num_threads=1)
    arrays.append(arr)
   for target,mask in zip(masks,screen(*arrays)):target|=mask
  for target,mask in zip(counts,masks):target+=(mask&(labels>0)).astype('uint16')
  for ix,identifier in [(None,scope['aggregate_id'])]+list(enumerate(ids,1)):
   row=summarize_zone(identifier,labels>0 if ix is None else labels==ix,*masks);row.update(acquisition_datetime=when,display_on_map=False);acquisition_stats.append(row)
  print('processed acquisition',number+1,'/',len(groups),flush=True)
 rows=[summarize_zone(identifier,labels>0 if ix is None else labels==ix,*counts)for ix,identifier in [(None,scope['aggregate_id'])]+list(enumerate(ids,1))];artifacts=[]
 for name,arr in zip(['source-footprint-count','evaluable-count','flood-detection-count','advisory-flagged-count'],counts):
  p=O/(name+'.tif');arr[labels==0]=65535
  with rasterio.open(p,'w',driver='GTiff',height=dims[0],width=dims[1],count=1,dtype='uint16',crs='EPSG:6933',transform=tr,nodata=65535,compress='deflate',tiled=True)as out:out.write(arr,1)
  artifacts.append({'role':name,'path':p.as_posix(),'sha256':digest(p)})
 p=O/'acquisition-statistics.json';p.write_text(json.dumps(acquisition_stats,indent=2,allow_nan=False),encoding='utf8');artifacts.append({'role':'acquisition-statistics','path':p.as_posix(),'sha256':digest(p)})
 manifest={'scope_id':scope['scope_id'],'zone_count':len(zones),'dataset':'cems-gfm-june2024','dataset_label':'CEMS GFM Sentinel-1 flood context','source_url':'https://stac.eodc.eu/api/v1/collections/GFM','period_start':period_start,'period_end':period_end,'boundary_sha256':digest(boundary),'zones_sha256':digest(zonespath),'native_resolution_m':20,'analysis_resolution_m':300,'analysis_crs':'EPSG:6933','catalog_items':len(items),'acquisitions':len(groups),'bands':BANDS,'sources':sources,'artifacts':artifacts,'records':rows,'quality_rule':'flood nonnodata AND reference_water=0 AND exclusion=0 AND likelihood in0..100 AND advisory=0; no arbitrary likelihood threshold','limitations':['Nearest native-pixel samples on a300m equal-area grid; sampled area, not exhaustive20m flood extent.','Any flood means at least one quality-evaluable acquisition classified flood; it is not flow, water volume or duration.','Reference water includes normal permanent and seasonal water; excluded/reference pixels are not evidence of dry land.','Missing/never-evaluable zones have null flood area and fraction, never artificial zero.','Only complete catalog-selected '+period_start[:7]+' archive acquired, not all history.','Different acquisition times are not daily samples; same timestamp scene-tiles are unioned before counts.']}
 if identity_namespace:manifest.update(dataset='cems-gfm-'+period_start[:7],context_identity_namespace=identity_namespace)
 (O/'manifest.json').write_text(json.dumps(manifest,indent=2,allow_nan=False),encoding='utf8');print(json.dumps({'status':'COMPLETE','items':len(items),'acquisitions':len(groups),'records':len(rows),'basin':rows[0]}))
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--catalog',type=Path);p.add_argument('--output',type=Path);p.add_argument('--period-start',default='2024-06-01');p.add_argument('--period-end',default='2024-06-30');p.add_argument('--identity-namespace');p.add_argument('--scope-manifest',type=Path);a=p.parse_args();main(a.catalog,a.output,a.period_start,a.period_end,a.identity_namespace,a.scope_manifest)
