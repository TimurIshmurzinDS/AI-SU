"""Source-backed historical population context; never an HPP exposure/impact estimate."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.windows import from_bounds,Window
from pyproj import Geod
from shapely.geometry import shape,mapping
from shapely.ops import unary_union
from sqlalchemy import text

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_basin_precipitation import download_cog
SCOPE='ili-balkhash-connected-v1'
BASE='https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj'
GEOD=Geod(ellps='WGS84')


def aggregate_population(values,valid,labels,row_area,count):
    if values.shape!=valid.shape or values.shape!=labels.shape:raise ValueError('Grid shapes differ')
    if np.any(valid & (~np.isfinite(values) | (values<0))):raise ValueError('Invalid population count')
    inside=labels>0;usable=inside & valid
    weights=np.broadcast_to(row_area[:,None],labels.shape)
    counts=np.bincount(labels[usable],minlength=count+1)
    sums=np.bincount(labels[usable],weights=values[usable],minlength=count+1)
    areas=np.bincount(labels[inside],weights=weights[inside],minlength=count+1)
    observed=np.bincount(labels[usable],weights=weights[usable],minlength=count+1)
    return [{'estimated_population':float(sums[i]) if counts[i] else None,
        'grid_area_km2':float(areas[i]),'observed_area_km2':float(observed[i]),
        'observed_area_fraction':min(1.,float(observed[i]/areas[i])) if areas[i] else None,
        'status':'MODELLED_POPULATION_IN_OBSERVED_CELLS' if counts[i] else 'NO_OBSERVED_MODEL_CELLS'} for i in range(count+1)]


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    raw=(ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson').read_bytes()
    boundary_sha=hashlib.sha256(raw).hexdigest()
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_bytes())
    if boundary_sha!=scope['boundary']['sha256']:raise ValueError('Boundary checksum mismatch')
    features=json.loads((ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson').read_bytes())['features']
    features=sorted(features,key=lambda f:str(f['properties']['HYBAS_ID']))
    basin=unary_union([shape(f['geometry']) for f in json.loads(raw)['features']])
    rows=[];sources=[];common_transform=None
    for year in (2010,2020):
        grids=[]
        for country in ('KAZ','CHN','KGZ'):
            name=f'{country.lower()}_ppp_{year}_1km_Aggregated_UNadj.tif'
            url=f'{BASE}/{year}/{country}/{name}'
            path,proof=download_cog(url,ROOT/'AI-For-Energy-parser/storage/evidence/worldpop'/name)
            sources.append({**proof,'year':year,'country':country,'unit':'people_per_grid_cell',
                'dataset_documentation':'https://hub.worldpop.org/geodata/summary?id=34879',
                'license':'CC BY 4.0','dataset_doi':'10.5258/SOTON/WP00671'})
            grids.append(path)
            print(json.dumps({'year':year,'country':country,'downloaded':True}),flush=True)
        with rasterio.open(grids[0]) as first:
            if first.crs.to_epsg()!=4326 or first.count!=1 or any(abs(r-1/120)>1e-8 for r in first.res):
                raise ValueError('Unexpected WorldPop grid')
            w=from_bounds(*basin.bounds,transform=first.transform)
            left,top=math.floor(w.col_off),math.floor(w.row_off)
            window=Window(left,top,math.ceil(w.col_off+w.width)-left,math.ceil(w.row_off+w.height)-top)
            transform=first.window_transform(window);dims=int(window.height),int(window.width)
            west,south,east,north=rasterio.windows.bounds(window,first.transform)
        if common_transform is not None and transform!=common_transform:raise ValueError('Population grid changed between years')
        common_transform=transform
        labels=rasterize([(f['geometry'],i+1) for i,f in enumerate(features)],out_shape=dims,transform=transform,
            fill=0,dtype='uint16',all_touched=False)
        values=np.zeros(dims,dtype='float64');valid=np.zeros(dims,dtype=bool)
        for path in grids:
            with rasterio.open(path) as src:
                if src.crs.to_epsg()!=4326 or src.count!=1 or src.res!=(abs(transform.a),abs(transform.e)):
                    raise ValueError('Source country grids have different resolution')
                w=from_bounds(west,south,east,north,transform=src.transform)
                if any(abs(v-round(v))>1e-5 for v in (w.col_off,w.row_off,w.width,w.height)):
                    raise ValueError('Unaligned country grids; no implicit resampling allowed')
                x=src.read(1,window=Window(round(w.col_off),round(w.row_off),dims[1],dims[0]),boundless=True,masked=True)
                a=np.asarray(x.filled(-9999),dtype='float64');usable=~np.ma.getmaskarray(x)&np.isfinite(a)&(a>=0)
                # National counts are additive even when aggregated border cells overlap.
                values[usable]+=a[usable];valid|=usable
        row_area=[]
        for r in range(dims[0]):
            x,y=transform*(0,r);x2,y2=transform*(1,r+1)
            row_area.append(abs(GEOD.polygon_area_perimeter([x,x2,x2,x],[y,y,y2,y2])[0])/1e6)
        metrics=aggregate_population(values,valid,labels,np.array(row_area),len(features))
        for i,f in enumerate(features,1):rows.append({'zone_id':str(f['properties']['HYBAS_ID']),'year':year,**metrics[i]})
        selected=metrics[1:];grid=sum(m['grid_area_km2'] for m in selected);obs=sum(m['observed_area_km2'] for m in selected)
        rows.append({'zone_id':'ili-balkhash-full-basin','year':year,
            'estimated_population':sum(m['estimated_population'] or 0 for m in selected) if obs else None,
            'grid_area_km2':grid,'observed_area_km2':obs,'observed_area_fraction':obs/grid,
            'status':'MODELLED_POPULATION_IN_OBSERVED_CELLS' if obs else 'NO_OBSERVED_MODEL_CELLS'})
    result={'schema_version':'ili-balkhash-population/v1','dataset':'WorldPop 1km UN-adjusted counts',
        'boundary_sha256':boundary_sha,'years':[2010,2020],'zone_count':len(features)+1,'sources':sources,'records':rows,
        'method':'NATIVE_1KM_COUNTRY_COUNTS_SUMMED_AND_ASSIGNED_BY_L7_PIXEL_CENTRE_NO_RESAMPLING',
        'unit':'modelled_people','exposure_inferred':False,'causal_inference_allowed':False,
        'limitations':['Historical model estimates, not current census observations or people affected by any HPP.',
            'People per grid cell are summed; they are not density multiplied by area.',
            'National aggregated border cells are additive; unobserved cells remain unknown, never zero.',
            'Pixel-centre boundary allocation is approximate at 1km; no synthetic fractional-person precision claim.',
            'Observed-area fraction describes raster availability, including national model domains, not population accuracy.']}
    if args.apply:
        from backend.analytics.service import engine
        db=engine()
        try:
            with db.begin() as c:
                c.execute(text('''CREATE TABLE IF NOT EXISTS reviewed_basin_population_year(scope_id TEXT NOT NULL,
                    zone_id TEXT NOT NULL,year INTEGER NOT NULL,value_numeric DOUBLE PRECISION,
                    metadata_json TEXT NOT NULL,PRIMARY KEY(scope_id,zone_id,year))'''))
                for row in rows:
                    metadata=json.dumps({**row,'boundary_sha256':boundary_sha,'method':result['method'],
                        'unit':'modelled_people','source_sha256':[s['sha256'] for s in sources if s['year']==row['year']]},sort_keys=True)
                    params={'s':SCOPE,'z':row['zone_id'],'y':row['year'],'v':row['estimated_population'],'m':metadata}
                    previous=c.execute(text('SELECT metadata_json FROM reviewed_basin_population_year WHERE scope_id=:s AND zone_id=:z AND year=:y'),params).scalar_one_or_none()
                    if previous is not None and previous!=metadata:raise ValueError('Population evidence fingerprint changed')
                    c.execute(text('''INSERT INTO reviewed_basin_population_year VALUES(:s,:z,:y,:v,:m)
                        ON CONFLICT(scope_id,zone_id,year) DO NOTHING'''),params)
        finally:db.dispose()
    target=ROOT/'data/assessment_context/ili_balkhash_population_manifest.json'
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps({'records':len(rows),'applied':args.apply,'basin':[r for r in rows if r['zone_id']=='ili-balkhash-full-basin']}))


if __name__=='__main__':main()
