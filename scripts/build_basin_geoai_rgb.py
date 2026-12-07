"""True-colour browse mosaic; dates vary, clouds retained, no reflectance claims."""
from pathlib import Path
from datetime import datetime,timezone
import json
import math
import sys
import numpy as np
import rasterio
from rasterio.enums import ColorInterp
from rasterio.warp import reproject, Resampling
from rasterio.features import rasterize,shapes
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform,unary_union

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import OUTPUT,STORE,digest,save,validate_zones
CATALOG=ROOT/'output/basin-coverage/geoai-20261117/catalogs/sentinel-2-l2a/basin-items.geojson'


def select_scenes(items):
    grouped={}
    for item in items:
        if 'visual' not in item['assets']:
            continue
        p=item['properties'];key=p['grid:code']
        rank=(p.get('s2:nodata_pixel_percentage',100)>=10,p.get('eo:cloud_cover',100),p.get('s2:nodata_pixel_percentage',100),p.get('datetime',''),item['id'])
        if key not in grouped or rank<grouped[key][0]:
            grouped[key]=(rank,item)
    return [grouped[key][1] for key in sorted(grouped)]


def fetch_overview(item):
    url=item['assets']['visual']['href']
    path=STORE/'sentinel2_rgb'/f"{item['id']}-300m-overview.tif"
    side=path.with_suffix('.source.json')
    if path.exists() and side.exists():
        proof=json.loads(side.read_text(encoding='utf-8'))
        if proof['source_url']!=url or proof['sha256']!=digest(path):
            raise ValueError('RGB cached overview identity mismatch')
        return path,proof
    path.parent.mkdir(parents=True,exist_ok=True)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_TIMEOUT='90',GDAL_HTTP_MAX_RETRY='3',GDAL_HTTP_RETRY_DELAY='2'):
        with rasterio.open(url) as src:
            if src.count!=3 or src.dtypes!=('uint8','uint8','uint8'):
                raise ValueError('Expected RGB byte visual source')
            height=math.ceil(src.height*abs(src.res[1])/300)
            width=math.ceil(src.width*abs(src.res[0])/300)
            data=src.read(out_shape=(3,height,width),resampling=Resampling.nearest)
            mask=src.dataset_mask(out_shape=(height,width),resampling=Resampling.nearest)
            grid=src.transform*src.transform.scale(src.width/width,src.height/height)
            profile=dict(driver='GTiff',count=3,dtype='uint8',crs=src.crs,transform=grid,width=width,height=height,compress='deflate',nodata=0)
            with rasterio.open(path,'w',**profile) as dst:
                dst.write(data);dst.write_mask(mask);dst.colorinterp=(ColorInterp.red,ColorInterp.green,ColorInterp.blue)
            proof={'scene_id':item['id'],'source_url':url,'local_path':str(path.relative_to(ROOT)),
                   'retrieved_at':datetime.now(timezone.utc).isoformat(),
                   'sha256':digest(path),'hash_scope':'DERIVED_300M_OVERVIEW_NOT_COMPLETE_REMOTE_COG',
                   'scene_datetime':item['properties']['datetime'],'grid_code':item['properties']['grid:code'],
                   'catalog_cloud_percent':item['properties'].get('eo:cloud_cover'),
                   'catalog_nodata_percent':item['properties'].get('s2:nodata_pixel_percentage'),
                   'source_shape':list(src.shape),'available_source_overviews':src.overviews(1),
                   'overview_shape':[height,width],'native_crs':str(src.crs)}
    save(side,proof)
    return path,proof


def render_preview(manifest_path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    with rasterio.open(ROOT/manifest['raster_path']) as src:
        rgba=np.dstack([np.moveaxis(src.read(),0,2),src.dataset_mask()]);b=src.bounds
    fig,ax=plt.subplots(figsize=(15,8));ax.set_facecolor('#edf0f2')
    ax.imshow(rgba,extent=[b.left/1000,b.right/1000,b.bottom/1000,b.top/1000])
    ax.set_title('Ili-Balkhash transboundary basin | Sentinel-2 visual mosaic',fontsize=17,pad=16)
    ax.set_xlabel('EPSG:6933 easting (km)');ax.set_ylabel('EPSG:6933 northing (km)')
    fraction=manifest['records'][0]['valid_fraction']
    fig.text(.5,.02,f"June-September 2024 | {len(manifest['sources'])} scenes | 300 m display sampling | {fraction:.2%} data coverage | Clouds retained; mixed acquisition dates",ha='center',fontsize=10)
    fig.tight_layout(rect=(0,.04,1,1));target=OUTPUT/'sentinel2-rgb-preview.png';fig.savefig(target,dpi=140);plt.close(fig)
    manifest.update(preview_path=str(target.relative_to(ROOT)),preview_sha256=digest(target))
    save(manifest_path,manifest)


def main():
    boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    basin=unary_union([shape(f['geometry']) for f in json.loads(boundary.read_text(encoding='utf-8'))['features']])
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
    if digest(boundary)!=scope['boundary']['sha256']:
        raise ValueError('Boundary hash mismatch')
    catalog_manifest=json.loads(CATALOG.with_name('manifest.json').read_text(encoding='utf-8'))
    if catalog_manifest['boundary_sha256']!=digest(boundary) or not catalog_manifest.get('complete_pagination'):
        raise ValueError('Catalog scope or pagination integrity failure')
    features=json.loads(CATALOG.read_text(encoding='utf-8'))['features']
    selected=select_scenes([f for f in features if shape(f['geometry']).intersects(basin)])
    initial_scene_count=len(selected)
    save(OUTPUT/'sentinel2-rgb-selected-scenes.json',{'type':'FeatureCollection','features':selected})
    with rasterio.open(OUTPUT/'dem-basin-300m.tif') as template:
        profile=template.profile.copy();dims=template.shape;grid=template.transform;crs=template.crs
    zones=json.loads((ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson').read_text(encoding='utf-8'))['features']
    zones=sorted(zones,key=lambda f:str(f['properties']['HYBAS_ID']));validate_zones(zones,basin)
    project=Transformer.from_crs(4326,crs,always_xy=True).transform
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=dims,transform=grid,dtype='uint16')
    result=np.zeros((3,*dims),dtype='uint8');lineage=np.zeros(dims,dtype='uint16');proofs=[]
    # Lowest scene-level cloud percentage wins overlap; no pixel cloud masking is claimed.
    selected.sort(key=lambda f:(f['properties'].get('eo:cloud_cover',100),f['id']))
    for index,item in enumerate(selected,1):
        path,proof=fetch_overview(item)
        temp=np.zeros_like(result);mask=np.zeros(dims,dtype='uint8')
        with rasterio.open(path) as src:
            for band in range(3):
                reproject(rasterio.band(src,band+1),temp[band],src_transform=src.transform,src_crs=src.crs,
                          dst_transform=grid,dst_crs=crs,src_nodata=0,dst_nodata=0,resampling=Resampling.nearest)
            reproject(src.dataset_mask(),mask,src_transform=src.transform,src_crs=src.crs,
                      dst_transform=grid,dst_crs=crs,src_nodata=0,dst_nodata=0,resampling=Resampling.nearest)
        use=(mask>0)&(labels>0)&(lineage==0)
        result[:,use]=temp[:,use];lineage[use]=index
        proof['scene_index']=index;proof['contributed_grid_pixels']=int(use.sum());proofs.append(proof)
        print(json.dumps({'scene':item['id'],'processed':index,'total':len(selected),'covered_fraction':float(np.count_nonzero(lineage)/np.count_nonzero(labels))}),flush=True)
        if index==len(selected):
            missing=(labels>0)&(lineage==0)
            if np.any(missing):
                gap=unary_union([shape(g) for g,v in shapes(missing.astype('uint8'),mask=missing,transform=grid) if v])
                to_wgs=Transformer.from_crs(crs,4326,always_xy=True).transform
                gap=transform(to_wgs,gap)
                used={f['id'] for f in selected};candidates=[]
                for candidate in features:
                    if candidate['id'] in used or 'visual' not in candidate['assets']:continue
                    overlap=shape(candidate['geometry']).intersection(gap).area
                    if overlap>1e-10:
                        cp=candidate['properties']
                        candidates.append((-overlap,cp.get('s2:nodata_pixel_percentage',100)>=10,cp.get('eo:cloud_cover',100),candidate['id'],candidate))
                if candidates:
                    candidate=min(candidates,key=lambda x:x[:4])[-1]
                    selected.append(candidate)
                    print(json.dumps({'fallback_scene':candidate['id'],'remaining_pixels':int(missing.sum())}),flush=True)
    rgb=OUTPUT/'sentinel2-rgb-basin-300m.tif';idx=OUTPUT/'sentinel2-rgb-scene-index-300m.tif'
    profile.update(count=3,dtype='uint8',nodata=0)
    with rasterio.open(rgb,'w',**profile) as dst:
        dst.write(result);dst.write_mask((lineage>0).astype('uint8')*255);dst.colorinterp=(ColorInterp.red,ColorInterp.green,ColorInterp.blue)
    profile.update(count=1,dtype='uint16')
    with rasterio.open(idx,'w',**profile) as dst:dst.write(lineage,1)
    save(OUTPUT/'sentinel2-rgb-selected-scenes.json',{'type':'FeatureCollection','features':selected})
    records=[]
    for number,identifier in [(None,'ili-balkhash-full-basin')]+[(i+1,str(f['properties']['HYBAS_ID'])) for i,f in enumerate(zones)]:
        inside=labels>0 if number is None else labels==number;n=int(inside.sum());good=int(np.count_nonzero(inside&(lineage>0)))
        records.append({'zone_id':identifier,'grid_pixels':n,'valid_pixels':good,'valid_fraction':good/n if n else None,
                        'grid_area_km2':n*.09,'missing_grid_area_km2':(n-good)*.09})
    save(OUTPUT/'sentinel2-rgb-manifest.json',{'dataset':'Sentinel-2 L2A TCI visual mosaic','period':'2024-06-01/2024-09-30',
        'boundary_sha256':digest(boundary),'catalog_sha256':digest(CATALOG),
        'catalog_manifest_sha256':digest(CATALOG.with_name('manifest.json')),'resolution_m':300,'crs':str(crs),
        'raster_path':str(rgb.relative_to(ROOT)),'raster_sha256':digest(rgb),'scene_index_path':str(idx.relative_to(ROOT)),
        'scene_index_sha256':digest(idx),'sources':proofs,'records':records,
        'initial_scene_count':initial_scene_count,'fallback_scene_count':len(proofs)-initial_scene_count,
        'limitations':['Visual RGB display product, not surface reflectance or analytical measurement.',
            'Different acquisition dates per scene; no claim of a single-date image.',
            'Clouds, haze, snow and cloud shadows are retained; catalog cloud percentage is scene-level only.',
            'Native TCI COG overviews are sampled at 300m; archived source windows are derived, not full native10m imagery.',
            'Overlap priority is lower catalog scene cloud percentage; scene-index raster identifies each contributed pixel.']})
    render_preview(OUTPUT/'sentinel2-rgb-manifest.json')
    print(json.dumps({'complete':'sentinel2_rgb','scenes':len(proofs),'coverage':records[0]['valid_fraction']}),flush=True)


if __name__=='__main__':main()
