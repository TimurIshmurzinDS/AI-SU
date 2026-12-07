"""Derive a Kazakhstan-only management scope and clipped source references.

No observations, previous publications or DWH rows are modified. The management
polygon is published research geometry, not an official legal boundary vector.
"""
from pathlib import Path
import hashlib
import json
import math
import pyogrio
from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import shape,mapping,Point
from shapely.ops import unary_union,transform

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118'
SCOPE='balkhash-alakol-kz-v1'
BASINS=ROOT/'AI-For-Energy-parser/storage/publications/kazakhstan_water/basin_boundaries.geojson'
ADMIN=ROOT/'AI-For-Energy-parser/storage/publications/kazakhstan_water/administrative_boundaries.geojson'
PINNED={BASINS:'2fff5ed1c70e43ace85ec42fd53087af9c351e8fe00d8f7dd1f32c162cebbe8b',ADMIN:'735e0931af52cb4c34ace2ce91880c8ac15a730f78b48e0dbf2e067c09961008'}
PROJECT=Transformer.from_crs(4326,6933,always_xy=True).transform


def digest(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()


def read(path):return json.loads(path.read_text(encoding='utf8'))
def area(geometry):return transform(PROJECT,geometry).area/1e6
def proof(path,**extra):return {'path':path.relative_to(ROOT).as_posix(),'sha256':digest(path),**extra}


def immutable_write(path,value):
    data=(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('utf8')
    if path.exists():
        if path.read_bytes()!=data:raise ValueError('Changed immutable output: '+str(path))
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb')as f:f.write(data)


def dimension_parts(geometry,polygon):
    allowed=('Polygon','MultiPolygon')if polygon else('LineString','MultiLineString')
    if geometry.geom_type in allowed:return geometry
    if geometry.is_empty:return geometry
    parts=[dimension_parts(g,polygon)for g in getattr(geometry,'geoms',[])]
    return unary_union([p for p in parts if not p.is_empty])


def scope_boundary(management,country_features):
    country=unary_union([make_valid(g) for g in country_features])
    result=dimension_parts(make_valid(management).intersection(country),True)
    if result.is_empty or not result.is_valid:raise ValueError('Invalid scope geometry')
    return result


def clip_features(features,boundary,id_field,source,*,polygon):
    clipped=[];originals=[];repairs=[];seen=set()
    for f in features:
        identifier=str(f['properties'][id_field])
        if identifier in seen:raise ValueError('Duplicate source feature ID: '+identifier)
        seen.add(identifier);original=shape(f['geometry'])
        valid=original if original.is_valid else make_valid(original)
        if not valid.intersects(boundary):continue
        cut=dimension_parts(valid.intersection(boundary),polygon)
        if cut.is_empty or (cut.area if polygon else cut.length)<=0:continue
        if not cut.is_valid:raise ValueError('Invalid clipped reference')
        if not original.is_valid:
            repairs.append({'reference_feature_id':source+':'+identifier,'method':'shapely.make_valid','area_delta_km2':area(valid)-area(original)})
        props=dict(f['properties']);props.update(reference_feature_id=source+':'+identifier,scope_id=SCOPE,
            geometry_derivation='SOURCE_INTERSECTION_WITH_KAZAKHSTAN_MANAGEMENT_SCOPE',
            source_geometry_sha256=hashlib.sha256(json.dumps(f['geometry'],sort_keys=True,separators=(',',':')).encode()).hexdigest())
        if polygon:props.update(source_area_km2=area(valid),clipped_area_km2=area(cut))
        clipped.append({'type':'Feature','id':source+':'+identifier,'properties':props,'geometry':mapping(cut)})
        originals.append(f)
    return clipped,originals,repairs


def partition_audit(features,boundary):
    geoms=[shape(f['geometry'])for f in features];union=unary_union(geoms)
    total=area(boundary);covered=area(union)
    return {'boundary_area_km2':total,'union_area_km2':covered,
            'uncovered_area_km2':area(boundary.difference(union)),
            'outside_area_km2':area(union.difference(boundary)),
            'overlap_area_km2':max(0,sum(area(g)for g in geoms)-covered),
            'coverage_fraction':covered/total}


def analytical_partition(source_zones,boundary):
    # Management areas outside HydroBASINS remain a distinct analytical class.
    zones=json.loads(json.dumps(source_zones))
    for f in zones:f['properties'].update(zone_id=str(f['properties']['HYBAS_ID']),source_class='hydrobasins_l7')
    residual=dimension_parts(boundary.difference(unary_union([shape(f['geometry'])for f in zones])),True)
    if not residual.is_empty:
        identifier=SCOPE+':management-residual'
        zones.append({'type':'Feature','id':identifier,'properties':{'zone_id':identifier,'scope_id':SCOPE,
            'reference_feature_id':identifier,'source_class':'management_residual',
            'name':'Management area outside source HydroBASINS partition',
            'geometry_derivation':'MANAGEMENT_SCOPE_MINUS_UNION_CLIPPED_HYDROBASINS_L7',
            'clipped_area_km2':area(residual)},'geometry':mapping(residual)})
    return zones


def collection(features,**metadata):return {'type':'FeatureCollection','metadata':metadata,'features':features}


def main():
    for path,sha in PINNED.items():
        if digest(path)!=sha:raise ValueError('Source boundary fingerprint changed')
    basins=read(BASINS);admin=read(ADMIN)
    management=next(shape(f['geometry'])for f in basins['features']if f['properties']['basin_id']=='BALKHASH_ALAKOL')
    country=unary_union([make_valid(shape(f['geometry']))for f in admin['features']])
    boundary=scope_boundary(management,[country]);OUT.mkdir(parents=True,exist_ok=True)
    checks={'alakol':(81.76,46.17),'sasykkol':(80.98,46.47),'balkhash':(74.5,46.5)}
    if not all(boundary.covers(Point(*p))for p in checks.values()):raise ValueError('Missing required lake system')
    if boundary.covers(Point(81.33,43.91)) or area(boundary.difference(country))>1e-6:raise ValueError('Scope not Kazakhstan-only')
    boundarypath=OUT/'boundary.geojson'
    immutable_write(boundarypath,collection([{'type':'Feature','id':SCOPE,'properties':{'scope_id':SCOPE,'basin_id':'BALKHASH_ALAKOL','name':'Balkhash-Alakol basin within Kazakhstan'},'geometry':mapping(boundary)}],
        derivation_method='PUBLISHED_RESEARCH_MANAGEMENT_POLYGON_INTERSECTION_CARTOGRAPHIC_KAZAKHSTAN',official_legal_vector=False))
    manifests={}
    for p in (ROOT/'AI-For-Energy-parser/storage/bronze/derived/hydro_wave1').glob('*bbox_subset.json'):
        m=read(p);manifests[m['source_name'],m.get('hydrobasins_level')]=m
    specs=[('HydroBASINS',7,'hybas_as_lev07_v1c.shp','l7',True),('HydroBASINS',12,'hybas_as_lev12_v1c.shp','l12',True),
        ('HydroRIVERS',None,'HydroRIVERS_v10_as_shp/HydroRIVERS_v10_as.shp','rivers',False),
        ('HydroLAKES',None,'HydroLAKES_polys_v10_shp/HydroLAKES_polys_v10.shp','lakes',True)]
    refs=[];partitions={};repair_log=[];native_proofs=[]
    for source,level,layer,key,polygon in specs:
        m=manifests[source,level];sha=m['source_sha256'];archive=ROOT/f'AI-For-Energy-parser/storage/bronze/objects/{sha[:2]}/{sha}/original.zip'
        if digest(archive)!=sha:raise ValueError('Changed native archive: '+source)
        frame=pyogrio.read_dataframe('/vsizip/'+archive.as_posix()+'/'+layer,bbox=boundary.bounds)
        features=json.loads(frame.to_json(drop_id=True))['features']
        clipped,originals,repairs=clip_features(features,boundary,m['feature_id_field'],source,polygon=polygon)
        repair_log.extend(repairs)
        path=OUT/(key+'.geojson');originalpath=OUT/(key+'-original-selected.geojson')
        immutable_write(path,collection(clipped,scope_id=SCOPE,boundary_sha256=digest(boundarypath)))
        immutable_write(originalpath,collection(originals,role='UNCLIPPED_SOURCE_GEOMETRY_NOT_ACTIVE_SCOPE',source_sha256=sha))
        refs.append(proof(path,source_name=source,level=level,count=len(clipped),feature_id_field=m['feature_id_field'],
            original_path=originalpath.relative_to(ROOT).as_posix(),original_sha256=digest(originalpath),source_sha256=sha,source_url=m['source_url']))
        native_proofs.append(proof(archive,source_name=source,level=level,source_url=m['source_url']))
        if level:partitions[key]=partition_audit(clipped,boundary)
        print(json.dumps({'layer':key,'count':len(clipped),'partition':partitions.get(key)}),flush=True)
    audit={'status':'VERIFIED_RESEARCH_DERIVED_SCOPE','scope_id':SCOPE,'area_km2':area(boundary),'bounds':list(boundary.bounds),
        'source_management_area_km2':area(management),'removed_outside_country_km2':area(management.difference(country)),
        'country_containment_outside_area_km2':area(boundary.difference(country)),
        'lake_control_points':{k:{'coordinate':list(v),'contained':True}for k,v in checks.items()},'yining_china_excluded':True,
        'partitions':partitions,'source_geometry_repairs':repair_log,'native_archives':native_proofs}
    l7=next(r for r in refs if r['level']==7)
    analytical=analytical_partition(read(ROOT/l7['path'])['features'],boundary)
    analyticalpath=OUT/'analytical-zones.geojson'
    immutable_write(analyticalpath,collection(analytical,scope_id=SCOPE,boundary_sha256=digest(boundarypath),zone_id_field='zone_id'))
    audit['analytical_partition']=partition_audit(analytical,boundary)
    audit['analytical_zone_count']=len(analytical)
    if audit['analytical_partition']['uncovered_area_km2']>1e-6 or audit['analytical_partition']['outside_area_km2']>1e-6:
        raise ValueError('Analytical partition does not span management scope')
    immutable_write(OUT/'geometry-verification-v2.json',audit)
    manifest={'schema_version':1,'scope_id':SCOPE,'basin_id':'BALKHASH_ALAKOL','country':'KAZ','name':'Balkhash-Alakol basin within Kazakhstan',
        'scope_name':'Balkhash-Alakol basin within Kazakhstan',
        'boundary':proof(boundarypath),'zones':proof(analyticalpath,count=len(analytical),level=7,zone_id_field='zone_id',source_zone_count=l7['count'],residual_zone_count=len(analytical)-l7['count']),
        'references':refs,'artifacts':refs,
        'sources':[proof(BASINS,**basins['metadata']),proof(ADMIN,**admin['metadata'])],
        'legal_definition_url':'https://www.gov.kz/org/kroivr-water/documents/details/744463',
        'research_dataset_url':'https://zenodo.org/records/17077776','validation':proof(OUT/'geometry-verification-v2.json'),
        'limitations':['Published research management boundary intersected with cartographic Kazakhstan mask; not an official surveyed legal vector.',
            'Border-source mismatch is removed by explicit intersection; no national precision beyond source metadata is claimed.',
            'HydroBASINS partition differs from management boundaries; its residual is an explicit analytical management-residual feature with no fabricated HydroBASINS ID.',
            'Original source geometries are preserved separately and may extend outside Kazakhstan; only clipped reference artifacts define the active scope.',
            'Historical connected-scope statistics cannot be relabelled for this geometry; spatial statistics require recomputation.']}
    immutable_write(OUT/'manifest-v2.json',manifest)
    active=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json'
    if active.exists() and (OUT/'manifest.json').exists() and active.read_bytes()==(OUT/'manifest.json').read_bytes():
        # The first, pre-integration draft remains immutable at manifest.json.
        active.write_bytes((OUT/'manifest-v2.json').read_bytes())
    else:immutable_write(active,manifest)
    print(json.dumps({'scope_id':SCOPE,'zones':len(analytical),'manifest':proof(OUT/'manifest-v2.json')}))


if __name__=='__main__':main()
