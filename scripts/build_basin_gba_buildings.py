"""Stream separate GBA ODbL polygons from all tiles intersecting Microsoft envelope gaps."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import ijson
from pyproj import Transformer
from shapely.geometry import box,shape,mapping
from shapely.ops import transform,unary_union
from shapely import prepare
from shapely.strtree import STRtree
from scripts.build_basin_buildings import ROOT,OUT,download,digest,save,quadkey_bounds,clip_building

PROJECT=Transformer.from_crs(4326,3857,always_xy=True).transform
UNPROJECT=Transformer.from_crs(3857,4326,always_xy=True).transform
STORE=ROOT/'AI-For-Energy-parser/storage/evidence/gba_odbl'
DEST=OUT/'gba-odbl'


def tile_bounds(path):
    m=re.fullmatch(r'asiawest/e(\d+)_n(\d+)_e(\d+)_n(\d+)\.geojson',path)
    if not m:
        return None
    w,n,e,s=map(int,m.groups())
    return w,s,e,n


def to_wgs84(geometry):
    return transform(UNPROJECT,shape(geometry))


def reproject_and_clip(feature,basin):
    try:
        return clip_building({'geometry':mapping(to_wgs84(feature['geometry']))},basin),None
    except ValueError as exc:
        return None,str(exc)


def audit_retained():
    """Count provider-supplied origin labels; do not infer countries from tile envelopes."""
    manifest_path=DEST/'manifest.json'
    manifest=json.loads(manifest_path.read_bytes())
    regions=Counter(); origins=Counter(); pairs=Counter();count=0
    with (ROOT/manifest['footprints_path']).open(encoding='utf-8') as stream:
        for line in stream:
            feature=json.loads(line)
            props=feature['properties']['source_properties']
            region=str(props.get('region','UNKNOWN'))
            origin=str(props.get('source','UNKNOWN'))
            regions[region]+=1;origins[origin]+=1;pairs[region+'|'+origin]+=1;count+=1
    if count!=manifest['retained_features']:
        raise ValueError('Retained output count mismatch')
    manifest['provider_region_counts']=dict(regions)
    manifest['provider_source_counts']=dict(origins)
    manifest['provider_region_source_counts']=dict(pairs)
    manifest['country_label_semantics']='Original provider region attribute, not independent administrative boundary validation'
    save(manifest_path,manifest)
    print(json.dumps({'verified_retained_features':count,'provider_region_counts':dict(regions),'provider_source_counts':dict(origins)}),flush=True)


def main():
    boundary=ROOT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    scope=json.loads((ROOT/'data/assessment_context/ili-balkhash-full-scope.json').read_bytes())
    if digest(boundary)!=scope['boundary']['sha256']:
        raise ValueError('Reviewed boundary changed')
    basin=shape(json.loads(boundary.read_bytes())['features'][0]['geometry'])
    prepare(basin)
    projected_basin=transform(PROJECT,basin)
    prepare(projected_basin)
    ms=json.loads((OUT/'download-plan.json').read_bytes())
    gap=basin.difference(unary_union([box(*quadkey_bounds(r['QuadKey'])) for r in ms['rows']]))
    api='https://huggingface.co/api/datasets/zhu-xlab/GBA.ODbLPolygon/tree/main?recursive=true&limit=1000'
    index_path=STORE/'file-index.json'
    index_proof=download(api,index_path,5_000_000)
    index=json.loads(index_path.read_bytes())
    if len(index)>=1000:
        raise ValueError('Index may require pagination')
    selected=[r for r in index if tile_bounds(r['path']) and gap.intersection(box(*tile_bounds(r['path']))).area>0]
    total_bytes=sum(r['size'] for r in selected)
    if total_bytes>4_000_000_000:
        raise ValueError('Selected GBA source size exceeds bounded 4GB acquisition')
    plan={'dataset':'GBA.ODbLPolygon','license':'ODbL-1.0','selection':'tiles intersecting Microsoft unavailable tile-envelope geometry; features clipped to full basin',
          'total_bytes':total_bytes,'tiles':selected,'index_provenance':index_proof,'boundary_sha256':digest(boundary)}
    save(DEST/'download-plan.json',plan)
    print(json.dumps({'selected_files':len(selected),'bytes':total_bytes}),flush=True)
    def get(row):
        url='https://huggingface.co/datasets/zhu-xlab/GBA.ODbLPolygon/resolve/main/'+row['path']
        path=STORE/row['path']
        proof=download(url,path,2_000_000_000)
        expected=row.get('lfs',{}).get('oid')
        if expected and proof['sha256']!=expected:
            raise ValueError('File content differs from official LFS SHA256')
        if proof['bytes']!=row['size']:
            raise ValueError('Size differs from official index')
        print(json.dumps({'downloaded':row['path'],'bytes':proof['bytes']}),flush=True)
        return row,path,proof
    with ThreadPoolExecutor(max_workers=2) as pool:
        acquired=list(pool.map(get,selected))
    zone_features=json.loads((ROOT/'output/basin-coverage/hydrobasins-l7-full-connected.geojson').read_bytes())['features']
    zone_geoms=[shape(z['geometry']) for z in zone_features]
    if len(zone_features)!=193 or unary_union(zone_geoms).symmetric_difference(basin).area>basin.area*1e-9:
        raise ValueError('Zones mismatch')
    tree=STRtree(zone_geoms);counts=[0]*193
    target=DEST/'basin-gba-odbl-footprints.geojsonl'
    partial=target.with_suffix('.partial')
    kept=raw=invalid=0;sources=[];reprojection_invalid=[]
    with partial.open('w',encoding='utf-8') as out:
        for row,path,proof in acquired:
            retained=scanned=bad=0
            with path.open('rb') as stream:
                for ordinal,feature in enumerate(ijson.items(stream,'features.item',use_float=True),1):
                    raw+=1;scanned+=1
                    source=shape(feature['geometry'])
                    if not source.is_valid or source.geom_type not in ('Polygon','MultiPolygon'):
                        invalid+=1;bad+=1;continue
                    if not projected_basin.intersects(source):
                        continue
                    geom,error=reproject_and_clip(feature,basin)
                    if error:
                        invalid+=1;bad+=1
                        reprojection_invalid.append({'tile':row['path'],'ordinal':ordinal,'reason':error})
                        continue
                    if geom is None:
                        continue
                    properties={'source_dataset':'GBA.ODbLPolygon','source_tile':row['path'],'source_ordinal':ordinal,
                                'source_sha256':proof['sha256'],'source_properties':feature.get('properties',{}),
                                'license':'ODbL-1.0','source_crs_override':'EPSG:3857 per provider README',
                                'identity_policy':'SEPARATE_SOURCE_NO_CROSS_DATASET_DEDUPLICATION'}
                    out.write(json.dumps({'type':'Feature','id':row['path']+':'+str(ordinal),'geometry':mapping(geom),'properties':properties},ensure_ascii=False,allow_nan=False)+'\n')
                    for i in tree.query(geom,predicate='intersects'):
                        counts[i]+=1
                    retained+=1;kept+=1
            sources.append({**proof,'source_tile':row['path'],'raw_features':scanned,'retained_features':retained,'invalid_features':bad})
            print(json.dumps({'processed':row['path'],'raw':scanned,'retained':retained,'total_retained':kept}),flush=True)
    partial.replace(target)
    manifest={'schema_version':'basin-gba-odbl-v1',**{k:plan[k] for k in ['dataset','license','selection','index_provenance','boundary_sha256']},
              'source_documentation':'https://github.com/zhu-xlab/GlobalBuildingAtlas',
              'source_dataset_card':'https://huggingface.co/datasets/zhu-xlab/GBA.ODbLPolygon',
              'license_url':'https://opendatacommons.org/licenses/odbl/1-0/',
              'attribution':'GlobalBuildingAtlas, Zhu et al.; OpenStreetMap contributors; Microsoft',
              'selected_files':len(selected),'downloaded_files':len(acquired),'complete_selected_file_download':len(acquired)==len(selected),
              'sources':sources,'raw_features':raw,'retained_features':kept,'invalid_features':invalid,
              'reprojection_invalid_features':reprojection_invalid,
              'footprints_path':target.relative_to(ROOT).as_posix(),'footprints_sha256':digest(target),
              'building_census_completeness':None,
              'zones':[{'zone_id':str(z['properties']['HYBAS_ID']),'intersecting_building_footprints':counts[i]} for i,z in enumerate(zone_features)],
              'limitations':['Separate source layer: not merged with Microsoft, not deduplicated by proximity.',
                            'ODbL subset contains OSM/Microsoft-derived polygons; global GBA product completeness does not apply to this subset.',
                            'Downloading all gap-intersecting files does not prove complete building detection in Chinese headwaters.',
                            'Provider explicitly instructs EPSG:3857 even when GeoJSON CRS metadata says EPSG:4326.',
                            'Subbasin intersection counts overlap and are not additive.']}
    save(DEST/'manifest.json',manifest)
    audit_retained()
    print(json.dumps({'retained_features':kept,'raw_features':raw,'invalid_features':invalid}),flush=True)


if __name__=='__main__':
    main()
