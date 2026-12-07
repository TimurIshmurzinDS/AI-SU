"""Native-grid GDO SPI1 2024 basin clipping and exact intersection-area weighted zone context."""
from pathlib import Path
import json,zipfile,hashlib,calendar
from datetime import date
import numpy as np,rasterio
from rasterio.windows import from_bounds,Window
from rasterio.transform import array_bounds
from shapely.geometry import shape,box,mapping
from shapely.ops import transform as geom_transform
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1]
B=ROOT/'output/basin-coverage/continuation-20261118/water-sources';O=B/'gdo-spi1-2024'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def source_period(tags):
 start=date.fromisoformat(tags['time'][:10])
 if start.day not in (1,11,21):raise ValueError('Unexpected source dekad date')
 end=start.replace(day=start.day+9 if start.day<21 else calendar.monthrange(start.year,start.month)[1])
 return {'period_start':start.isoformat(),'period_end':end.isoformat(),'source_period_start_tag':tags['35_START_PERIOD'],'source_period_end_tag':tags['36_END_PERIOD'],'period_semantics':'Display dekad from source time; original start/end tags retained because some source versions repeat monthly bounds'}
def build(provenance,output,year,*,scope_manifest=None):
 O=ROOT/Path(output);O.mkdir(parents=True,exist_ok=True)
 if isinstance(year,bool) or not isinstance(year,int):raise ValueError('Year must be an integer')
 from scripts.basin_analysis_scope import load_analysis_scope
 scope=load_analysis_scope(scope_manifest)
 boundary=scope['boundary_path'];zones=scope['zones_path'];basin=scope['basin'];features=scope['zones'];ids=[scope['aggregate_id']]+scope['zone_ids'];geoms=[basin]+[shape(f['geometry'])for f in features];pr=Transformer.from_crs(4326,6933,always_xy=True).transform
 archive=ROOT/provenance['path'];assert sha(archive)==provenance['sha256'];z=zipfile.ZipFile(archive);members=[n for n in z.namelist()if n.endswith('.tif')];assert len(members)==36
 with rasterio.open('/vsizip/'+archive.resolve().as_posix()+'/'+members[0])as d:
  if d.crs.to_epsg()!=4326 or d.res!=(0.25,0.25) or d.transform.b or d.transform.d:raise ValueError('Unexpected native grid')
  source_grid=(d.transform,d.crs,d.width,d.height)
  win=from_bounds(*basin.bounds,d.transform);c=int(np.floor(win.col_off));r=int(np.floor(win.row_off));win=Window(c,r,int(np.ceil(win.col_off+win.width))-c,int(np.ceil(win.row_off+win.height))-r);tr=d.window_transform(win);h,w=int(win.height),int(win.width)
 cells=[box(*rasterio.windows.bounds(Window(x,y,1,1),tr))for y in range(h)for x in range(w)];weights=np.zeros((len(geoms),h*w),dtype='float64')
 for i,g in enumerate(geoms):
  for j,cell in enumerate(cells):
   if g.intersects(cell):weights[i,j]=geom_transform(pr,g.intersection(cell)).area
 # Projected polygon chords can differ where the validated geographic
 # partition introduces extra vertices. Aggregate the same zone intersections
 # for additive basin statistics, retaining the independently measured error.
 partition_weights=weights[1:].sum(axis=0)
 discrepancy=float(np.abs(partition_weights-weights[0]).sum())
 if discrepancy>weights[0].sum()*1e-6:raise ValueError('Projected partition area mismatch')
 weights[0]=partition_weights
 rows=[];artifacts=[];metadata=[]
 for n in members:
  with rasterio.open('/vsizip/'+archive.resolve().as_posix()+'/'+n)as d:
   if (d.transform,d.crs,d.width,d.height)!=source_grid:raise ValueError('Source grids differ')
   tags=d.tags();assert d.dtypes==('float32',)and tags['07_DATA_UOM']=='dimensionless'and tags['28_PRODUCT_VERSION']=='2.0.0';a=d.read(1,window=win);a.reshape(-1)[weights[0]==0]=np.nan;profile=d.profile.copy();profile.update(width=w,height=h,transform=tr,compress='deflate');p=O/n
   with rasterio.open(p,'w',**profile)as out:out.write(a,1);out.update_tags(**tags)
   if date.fromisoformat(source_period(tags)['period_start']).year!=year:raise ValueError('Source period outside requested year')
   artifacts.append({'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'role':'spi1-native-grid-basin-intersection',**source_period(tags)});metadata.append(tags)
  vals=a.reshape(-1);valid=np.isfinite(vals)
  for i,identifier in enumerate(ids):
   total=float(weights[i].sum());good=valid&(weights[i]>0);denom=float(weights[i,good].sum());rows.append({'zone_id':identifier,**source_period(tags),'spi1_area_weighted_mean':float(np.dot(vals[good],weights[i,good])/denom)if denom else None,'valid_fraction':denom/total if total else None,'intersecting_cells':int((weights[i]>0).sum()),'valid_cells':int(good.sum()),'valid_intersection_area_km2':denom/1e6,'zone_area_km2':total/1e6})
 expected={f'{year}-{m:02d}-{day:02d}'for m in range(1,13)for day in (1,11,21)}
 if len(artifacts)!=36 or {a['period_start']for a in artifacts}!=expected:raise ValueError('Missing/duplicate annual periods')
 (O/'source-metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf8');(O/'copyright.txt').write_bytes(z.read('copyright.txt'))
 manifest={'dataset':'cems-gdo-era5-spi1-v2.0.0','dataset_label':'CEMS GDO ERA5 SPI-1','source_url':provenance['source_url'],'boundary_sha256':sha(boundary),'zones_sha256':sha(zones),'period_start':f'{year}-01-01','period_end':f'{year}-12-31','source_frequency':'10-day periods; rolling one-month accumulation','baseline_period':'1991-2020','units':'dimensionless','vertical_datum':'not_applicable','crs':'EPSG:4326','native_resolution_degrees':0.25,'method':'Native cells weighted by exact polygon intersection area projected EPSG:6933; no upsampling','license':'CC-BY-4.0 per archive copyright.txt; legacy noncommercial citation text retained in raster metadata','sources':[provenance],'artifacts':artifacts,'records':rows,'limitations':['Reanalysis-derived meteorological drought index; not measured flow, lake level or water volume.','Coarse cells may span multiple subbasins; spatial mean is not a newly fitted basin-wide SPI.','Raster boundary pixels retained whole where they intersect; statistics use exact intersection weights.',f'Only 36 source periods in calendar{year} acquired; not all history.']}
 manifest['scope_id']=scope['scope_id']
 manifest['partition_projection_absolute_difference_m2']=discrepancy
 manifest['basin_aggregation']='Sum of validated zone native-cell intersection areas; shared additive weights'
 (O/'manifest.json').write_text(json.dumps(manifest,indent=2,allow_nan=False),encoding='utf8');print(json.dumps({'periods':len(members),'records':len(rows),'artifacts':len(artifacts),'zones':len(ids)-1,'minimum_valid_fraction':min(r['valid_fraction']for r in rows)}))
 return manifest

def main():
 import argparse
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--scope-manifest');parser.add_argument('--output',type=Path)
 parser.add_argument('--provenance',type=Path,default=B/'gdo-archive-provenance.json')
 parser.add_argument('--year',type=int,default=2024);args=parser.parse_args()
 if args.scope_manifest and args.output is None:parser.error('--scope-manifest requires --output')
 build(json.loads(args.provenance.read_text(encoding='utf8')),args.output or O,args.year,scope_manifest=args.scope_manifest)
if __name__=='__main__':main()
