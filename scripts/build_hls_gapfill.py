"""Bounded QA-directed HLS gap filling; original June–September2024 product immutable."""
import argparse,json,sys
from pathlib import Path
from collections import defaultdict
import numpy as np
import rasterio
from rasterio.features import rasterize
from pyproj import Transformer
from shapely.geometry import shape,mapping
from shapely.ops import transform,unary_union
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import build_basin_water_indices as w
from scripts.build_basin_geoai_rasters import digest,save,validate_zones
OUT=ROOT/'output/basin-coverage/continuation-20261118/hls-gapfill'
OLD=ROOT/'output/basin-coverage/geoai-20261117/water-indices/hls'

def read(p):return json.loads(p.read_text(encoding='utf8'))

def candidate_pool(items,existing,per_tile=4):
    groups=defaultdict(list)
    for i in items:
        if i['id'] not in existing and all(b in i['assets'] for b in w.BANDS['hls']):groups[i['id'].split('.')[2]].append(i)
    result=[]
    for tile,group in sorted(groups.items()):
        ranked=sorted(group,key=lambda i:(float(i['properties'].get('eo:cloud_cover',100)),i['properties']['datetime'],i['id']))
        chosen=[];times=set()
        for i in ranked:
            stamp=i['properties']['datetime'][11:16]
            if stamp not in times:chosen.append(i);times.add(stamp)
            if len(chosen)==per_tile:break
        for i in ranked:
            if len(chosen)==per_tile:break
            if i not in chosen:chosen.append(i)
        result.extend(chosen)
    return result

def choose_candidate(candidates,missing,priority):
    scores=[]
    for name,indices in candidates.items():
        active=indices[missing[indices]];n=len(active)
        if n:scores.append((-int(priority[active].sum()),-n,name))
    return min(scores)[2] if scores else None

def merge_missing(old,values,valid):
    take=~np.isfinite(old)&valid&np.isfinite(values)
    result=old.copy();result[take]=values[take]
    return result,take

def proof(p,**extra):return dict(path=p.relative_to(ROOT).as_posix(),sha256=digest(p),bytes=p.stat().st_size,**extra)

def main(max_scenes,extra_candidates=None,resume=False,*,scope_manifest=None,output=None,baseline=None):
    OUT=Path(output).resolve() if output is not None else globals()["OUT"]
    OLD=Path(baseline).resolve() if baseline is not None else globals()["OLD"]
    if scope_manifest is not None and (output is None or baseline is None):raise ValueError("Explicit scope needs isolated output and baseline")
    if not 1<=max_scenes<=451:raise ValueError('Maximum451 reviewed alternative scenes')
    OUT.mkdir(parents=True,exist_ok=True)
    reuse_roots=(w.STORE,globals()['OUT']/'native-sources') if scope_manifest is not None else ()
    w.STORE=OUT/'native-sources'
    def native_asset(item,band):
        return w.download_asset(item,band,'hls',reuse_roots=reuse_roots)
    old=read(OLD/'manifest.json');old_sha=digest(OLD/'manifest.json')
    from scripts.basin_analysis_scope import load_analysis_scope
    scope=load_analysis_scope(scope_manifest)
    boundary=scope['boundary_path'];zonespath=scope['zones_path']
    if scope_manifest is not None and old.get('scope_id')!=scope['scope_id']:raise ValueError('Baseline scope mismatch')
    if digest(boundary)!=old['boundary_sha256'] or digest(zonespath)!=old['zones_sha256']:raise ValueError('Geometry changed')
    for a in old['artifacts']:
        if digest(ROOT/a['path'])!=a['sha256']:raise ValueError('Baseline artifact changed')
    basin=scope['basin'];zones=scope['zones']
    with w.GDAL_LOCK,rasterio.open(OLD/'mndwi-basin-300m.tif') as src:
        profile=src.profile.copy();grid=src.transform;dims=src.shape;original=src.read(1);original=np.where(original==src.nodata,np.nan,original)
    with w.GDAL_LOCK,rasterio.open(OLD/'source-footprint-basin-300m.tif') as src:footprint=src.read(1)>0
    with w.GDAL_LOCK,rasterio.open(OLD/'scene-index-basin-300m.tif') as src:scene_index=src.read(1)
    previous=None;previous_output=None
    if resume:
        import shutil
        previous=read(OUT/'manifest.json');checkpoint=OUT/'before-targeted';checkpoint.mkdir(exist_ok=True)
        for name in ['manifest.json','mndwi-basin-300m.tif','scene-index-basin-300m.tif','source-footprint-basin-300m.tif']:
            if not (checkpoint/name).exists():shutil.copyfile(OUT/name,checkpoint/name)
        with w.GDAL_LOCK,rasterio.open(OUT/'mndwi-basin-300m.tif')as src:previous_output=src.read(1);previous_output=np.where(previous_output==src.nodata,np.nan,previous_output)
        with w.GDAL_LOCK,rasterio.open(OUT/'scene-index-basin-300m.tif')as src:scene_index=src.read(1)
        with w.GDAL_LOCK,rasterio.open(OUT/'source-footprint-basin-300m.tif')as src:footprint=src.read(1)>0
    project=Transformer.from_crs(4326,6933,always_xy=True).transform
    labels=rasterize([(mapping(transform(project,shape(f['geometry']))),i+1) for i,f in enumerate(zones)],out_shape=dims,transform=grid,dtype='uint16')
    ids=scope['zone_ids'];zero={r['zone_id'] for r in old['records'][1:] if not r['valid_pixels']}
    priority=np.isin(labels,[i+1 for i,id in enumerate(ids) if id in zero]).ravel();inside=labels.ravel()>0
    selected={i['id'] for i in read(OLD/'selected-scenes.json')};items=candidate_pool(read(OLD/'catalog.json')['features'],selected)
    if extra_candidates:
        catalog={i['id']:i for i in read(OLD/'catalog.json')['features']};extras=read(Path(extra_candidates))
        if any(catalog.get(i['id'])!=i for i in extras):raise ValueError('Extra scene differs from verified source catalog')
        items=list({i['id']:i for i in items+extras}.values())
    save(OUT/'candidate-scenes.json',items)
    save(OUT/'plan.json',dict(baseline=proof(OLD/'manifest.json'),catalog=proof(OLD/'catalog.json'),max_scenes=max_scenes,max_candidates_per_tile=4,priority_zone_ids=sorted(zero),candidate_count=len(items),selection='Up to4 lowest-cloud alternatives per tile with distinct UTC minute overpass times first; then greedy missing QA pixels prioritizing originally empty zones. Fmask eligibility is not final reflectance validity.'))
    candidates={};sources=[s for s in previous['sources'] if s.get('band')!='Fmask'] if previous else [];qa_ledger=[];lookup={i['id']:i for i in items}
    for num,item in enumerate(items,1):
        path,pr=native_asset(item,'Fmask');sources.append(pr)
        cache=OUT/'qa-index-cache'/(item['id']+'.npz');cache.parent.mkdir(exist_ok=True)
        if cache.exists():
            with np.load(cache,allow_pickle=False) as z:
                if str(z['source_sha'])!=pr['sha256'] or str(z['baseline_sha'])!=old_sha:raise ValueError('QA cache mismatch')
                indices=z['indices']
        else:
            qa=w.native_sample(path,dims,grid,True);valid=(qa>=0)&(qa!=255)&((qa&31)==0)&(((qa>>6)&3)<2)&(labels>0)
            indices=np.flatnonzero(valid.ravel()).astype('int32');np.savez_compressed(cache,indices=indices,source_sha=pr['sha256'],baseline_sha=old_sha)
        candidates[item['id']]=indices
        qa_ledger.append(dict(item_id=item['id'],qa_eligible_pixels=len(indices),priority_missing_pixels=int(priority[indices].sum()),cache=proof(cache)))
        if num%10==0:print(json.dumps({'qa_checked':num,'total':len(items)}),flush=True)
        save(OUT/'qa-prefilter.json',qa_ledger);save(OUT/'source-downloads.json',sources)
    output=previous_output.copy() if previous_output is not None else original.copy()
    ledger=previous['scene_ledger'][old['selected_scenes']:] if previous else []
    for row in ledger:candidates.pop(row['item_id'],None)
    for num in range(max_scenes-len(ledger)):
        missing=(~np.isfinite(output)).ravel()&inside;name=choose_candidate(candidates,missing,priority)
        if name is None:break
        candidates.pop(name);item=lookup[name];arrays=[]
        for band in w.BANDS['hls']:
            path,pr=native_asset(item,band)
            if band!='Fmask':sources.append(pr)
            arrays.append(w.native_sample(path,dims,grid,band=='Fmask'))
        values,valid=w.mndwi('hls',*arrays);valid&=labels>0
        output,take=merge_missing(output,values,valid);scene_number=old['selected_scenes']+len(ledger)+1;scene_index[take]=scene_number
        footprint|=(arrays[0]!=-9999)&(arrays[1]!=-9999)&(labels>0)
        ledger.append(dict(scene_index=scene_number,item_id=name,datetime=item['properties']['datetime'],contributed_grid_pixels=int(take.sum()),priority_contributed_pixels=int((take.ravel()&priority).sum()),valid_fraction=float(np.isfinite(output[labels>0]).mean())))
        save(OUT/'scene-ledger.json',ledger);save(OUT/'source-downloads.json',sources)
        print(json.dumps(ledger[-1]),flush=True)
    if not np.array_equal(output[np.isfinite(original)],original[np.isfinite(original)]):raise ValueError('Existing values changed')
    if previous_output is not None and not np.array_equal(output[np.isfinite(previous_output)],previous_output[np.isfinite(previous_output)]):raise ValueError('Earlier gap-filled values changed')
    artifacts=[]
    for name,data,dtype,nodata in [('mndwi',np.where(np.isfinite(output),output,-9999),'float32',-9999),('scene-index',scene_index,'uint16',0),('source-footprint',footprint,'uint8',0)]:
        target=OUT/(name+'-basin-300m.tif');p=profile.copy();p.update(dtype=dtype,nodata=nodata,count=1)
        with w.GDAL_LOCK,rasterio.open(target,'w',**p) as dst:dst.write(data.astype(dtype),1)
        artifacts.append(proof(target,role=name))
    records=w.summarize(output,footprint,labels,ids,aggregate_id=scope['aggregate_id']);save(OUT/'zone-statistics.json',records)
    byid={r['zone_id']:r for r in records};before={r['zone_id']:r for r in old['records']}
    gain=[dict(zone_id=id,before_valid_pixels=before[id]['valid_pixels'],after_valid_pixels=byid[id]['valid_pixels'],gained_pixels=byid[id]['valid_pixels']-before[id]['valid_pixels']) for id in ids]
    save(OUT/'zone-gains.json',gain)
    for name in ['candidate-scenes.json','plan.json','qa-prefilter.json','source-downloads.json','scene-ledger.json','zone-statistics.json','zone-gains.json']:artifacts.append(proof(OUT/name))
    manifest={**{k:old[k] for k in ['dataset','dataset_label','source_url','boundary_sha256','zones_sha256','period_start','period_end','resolution_m','qa_policy','index','scale','offset','limitations']},'status':'ACQUIRED_GAPFILLED_BOUNDED','baseline_manifest':proof(OLD/'manifest.json'),'baseline_artifacts':old['artifacts'],'baseline_sources':old['sources'],'scope_id':scope['scope_id'],'zone_count':scope['zone_count'],'sources':sources,'artifacts':artifacts,'records':records,'scene_ledger':old['scene_ledger']+ledger,'additional_scene_count':len(ledger),'qa_candidate_count':len(items),'baseline_valid_fraction':old['records'][0]['valid_fraction'],'final_valid_fraction':records[0]['valid_fraction'],'remaining_zero_zones':sum(r['valid_pixels']==0 for r in records[1:]),'original_values_unchanged':True,'selection':f'Fill missing cells only; greedy actual Fmask-eligible gaps, priority{len(zero)} originally empty zones; unchanged native reflectance QA, max{max_scenes} scenes.'}
    original_raster=next(a for a in old['artifacts'] if a['role']=='mndwi')
    original_asset_id='asset_'+original_raster['sha256'][:32]
    if scope_manifest is not None:
        from scripts.ingest_scope_static_context import prepare
        original_asset_id=prepare(scope_manifest,OLD/'manifest.json','hls')['assets'][0]['asset_id']
    manifest.update(original_asset_id=original_asset_id,original_manifest_sha256=old_sha)
    if extra_candidates:manifest.update(targeted_candidate_proof=proof(Path(extra_candidates).resolve()),previous_gapfill_values_preserved=resume)
    save(OUT/'manifest.json',manifest);print(json.dumps({k:manifest[k] for k in ['additional_scene_count','final_valid_fraction','remaining_zero_zones']}),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--max-scenes',type=int,default=24);p.add_argument('--extra-candidates',type=Path);p.add_argument('--resume',action='store_true')
    p.add_argument('--scope-manifest');p.add_argument('--output',type=Path);p.add_argument('--baseline',type=Path)
    args=p.parse_args();main(args.max_scenes,args.extra_candidates,args.resume,scope_manifest=args.scope_manifest,output=args.output,baseline=args.baseline)
