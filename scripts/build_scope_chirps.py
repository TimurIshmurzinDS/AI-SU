"""Recompute monthly CHIRPS for a checked scope from full native sources."""
import argparse,json,math,sys
from pathlib import Path
import rasterio
from rasterio.windows import from_bounds,Window
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import build_basin_precipitation as kernel
from scripts.ingest_chirps_basin_context import immutable_json
from scripts.basin_analysis_scope import load_analysis_scope

def scope_window(month,bounds,folder,*,original=None,allow_download=False):
    original=original or {};proof=dict(original)
    if original.get('complete_source_sha256'):
        source=ROOT/original.get('complete_source_archive_path','AI-For-Energy-parser/storage/evidence/chirps_v3/sources/'+original['source_url'].rsplit('/',1)[-1])
    else:
        from scripts.complete_basin_precipitation_history import BASE
        url=BASE+'chirps-v3.0.'+month.replace('-','.')+'.tif'
        source=folder/'complete-sources'/url.rsplit('/',1)[-1]
        if not allow_download and not(source.exists()and source.with_suffix('.source.json').exists()):raise ValueError('Complete native source absent; explicit --allow-download required: '+month)
        source,download=kernel.download_cog(url,source)
        proof.update(month=month,source_url=url,source_name='CHIRPS v3.0 monthly final (USGS official mirror)',complete_source_sha256=download['sha256'],retrieved_at=download['retrieved_at'],etag=download.get('etag'),last_modified=download.get('last_modified'))
    return crop_verified_source(source,proof,bounds,folder/'native-windows')

def crop_verified_source(source,proof,bounds,folder,*,root=ROOT):
    if kernel.digest(source)!=proof['complete_source_sha256']:raise ValueError('Native source checksum mismatch')
    folder.mkdir(parents=True,exist_ok=True);path=folder/(proof['month']+'.tif');side=path.with_suffix('.json')
    if path.exists() and side.exists():
        old=json.loads(side.read_text(encoding='utf8'))
        if old['complete_source_sha256']!=proof['complete_source_sha256'] or old['requested_bounds']!=list(bounds) or kernel.digest(path)!=old['window_sha256']:raise ValueError('Existing native crop conflict')
        return path,old
    if path.exists() or side.exists():raise ValueError('Incomplete prior crop; inspect before retry')
    with rasterio.open(source)as src:
        kernel._validate_grid(src,bounds);raw=from_bounds(*bounds,transform=src.transform)
        left,top=math.floor(raw.col_off+1e-9),math.floor(raw.row_off+1e-9)
        window=Window(left,top,math.ceil(raw.col_off+raw.width-1e-9)-left,math.ceil(raw.row_off+raw.height-1e-9)-top)
        values=src.read(1,window=window,masked=True).filled(-9999).astype('float32')
        temporary=path.with_suffix('.partial.tif')
        with rasterio.open(temporary,'w',driver='GTiff',height=values.shape[0],width=values.shape[1],count=1,dtype='float32',crs=src.crs,transform=src.window_transform(window),nodata=-9999,compress='deflate')as dst:dst.write(values,1)
        temporary.replace(path)
    metadata={**proof,'requested_bounds':list(bounds),'archive_path':path.relative_to(root).as_posix(),
        'complete_source_archive_path':source.relative_to(root).as_posix(),'window_sha256':kernel.digest(path),
        'hash_scope':'ARCHIVED_REGIONAL_PIXEL_WINDOW_NOT_COMPLETE_REMOTE_COG','unit':'mm per calendar month',
        'method':'No resampling; native 0.05-degree pixel window'}
    immutable_json(side,metadata);return path,metadata

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scope-manifest',type=Path,required=True);p.add_argument('--folder',type=Path,required=True)
    p.add_argument('--source-publication',type=Path,default=ROOT/'data/assessment_context/ili_balkhash_precipitation.json');p.add_argument('--allow-download',action='store_true');a=p.parse_args()
    scope=load_analysis_scope(a.scope_manifest);folder=a.folder.resolve()
    if not folder.is_relative_to(ROOT):raise ValueError('Output must stay inside workspace')
    old=json.loads(a.source_publication.read_text(encoding='utf8'));sources={r['month']:r for r in old['sources']}
    def fetch(month,bounds,unused):
        return scope_window(month,bounds,folder,original=sources[month],allow_download=a.allow_download)
    publication=kernel.build(scope['boundary_path'],sorted(sources),scope_manifest=a.scope_manifest,source_fetcher=fetch)
    immutable_json(folder/'publication.json',publication)
    receipt={'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'zones':scope['zone_count'],
        'months':len(sources),'observations':len(publication['observations']),'publication_sha256':kernel.digest(folder/'publication.json'),
        'input_publication_sha256':kernel.digest(a.source_publication),'native_grid_resolution_degrees':.05,
        'minimum_valid_area_fraction':min(r['valid_area_fraction']for r in publication['observations']),
        'no_resampling':True,'historical_publication_unchanged':True}
    immutable_json(folder/'recomputation-verification.json',receipt);print(json.dumps(receipt))

if __name__=='__main__':main()
