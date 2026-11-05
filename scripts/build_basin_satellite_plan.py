"""Build six bounded EO requests from hashed source polygons; performs no acquisition."""
from __future__ import annotations
import calendar
import hashlib
import json
import sys
from pathlib import Path
from pyproj import Transformer
from shapely.geometry import mapping,shape,Point
from shapely.ops import transform

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
TO_AREA=Transformer.from_crs(4326,6933,always_xy=True).transform
FROM_AREA=Transformer.from_crs(6933,4326,always_xy=True).transform
KAPSHAGAY='ent_0c28ddba5e0b5fc3b0947e281f7cb37f'


def verified_crosswalk(row,entity,feature_id,boundary_sha):
    evidence=(row or {}).get('evidence_json') or {}
    return bool(row and row.get('subject_id')==entity
        and row.get('predicate')=='SOURCE_ID_HAS_REFERENCE_GEOMETRY'
        and row.get('object_id')==f'HydroLAKES:{feature_id}'
        and evidence.get('match_method')=='STABLE_HYDROLAKES_ID'
        and evidence.get('source_feature_id')==str(feature_id)
        and evidence.get('boundary_sha256')==boundary_sha
        and len(row.get('edge_sha256',''))==64 and len(evidence.get('source_sha256',''))==64)


def read_crosswalk():
    from backend.analytics.service import engine
    from sqlalchemy import text
    db=engine()
    try:
        with db.connect() as c:
            row=c.execute(text('''SELECT subject_id,predicate,object_id,evidence_json,edge_sha256
                FROM bridge_reviewed_basin_topology WHERE scope_id=:scope AND subject_id=:entity
                AND predicate='SOURCE_ID_HAS_REFERENCE_GEOMETRY' AND object_id='HydroLAKES:135' '''),
                {'scope':'ili-balkhash-connected-v1','entity':KAPSHAGAY}).mappings().one_or_none()
            return dict(row) if row else None
    finally:db.dispose()


def geometry_hash(geometry):
    return hashlib.sha256(json.dumps(geometry,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def make_job(feature,month,source_sha,entity_id):
    year,number=map(int,month.split('-'))
    end=calendar.monthrange(year,number)[1]
    original=feature['geometry'];polygon=shape(original)
    if not polygon.is_valid or polygon.is_empty or polygon.geom_type not in {'Polygon','MultiPolygon'}:raise ValueError('Valid source polygon required')
    projected=transform(TO_AREA,polygon)
    aoi_projected=projected.buffer(500)
    area=aoi_projected.area/1e6
    if area>2500:raise ValueError('AOI area exceeds bounded 2500 km2 limit')
    aoi=mapping(transform(FROM_AREA,aoi_projected))
    polygons=list(polygon.geoms) if polygon.geom_type=='MultiPolygon' else [polygon]
    vertices=sum(len(p.exterior.coords)+sum(len(r.coords) for r in p.interiors) for p in polygons)
    identifier=str(feature['properties']['Hylak_id'])
    flags=['HISTORICAL_REFERENCE_POLYGON_NOT_CURRENT_SHORELINE','COMPUTED_UNVALIDATED',
           'SEARCH_BUFFER_MAY_CONTAIN_UNRELATED_WATER','MONTHLY_COMPOSITE_NOT_SINGLE_DATE',
           'WATER_AREA_NOT_STORAGE_DISCHARGE_OR_POWER']
    if vertices>1000:flags.append('HIGH_GEOMETRY_COMPLEXITY_USE_TILED_PROCESSING')
    if entity_id is None:flags.append('CANONICAL_ENTITY_CROSSWALK_REQUIRED_BEFORE_DWH_INGEST')
    return {'request_id':f'hydrolakes-{identifier}-{month}','state':'PLANNED_NOT_OBSERVED',
        'canonical_entity_id':entity_id,'reference_object_id':'hydrolakes:'+identifier,
        'source_feature_id':identifier,'country':feature['properties'].get('Country'),
        'source_geometry':original,'source_geometry_sha256':geometry_hash(original),
        'source_file_sha256':source_sha,'source_path':'output/basin-coverage/hydrolakes-full-connected.geojson',
        'source_url':'https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10_shp.zip',
        'aoi_geometry':aoi,'aoi_geometry_sha256':geometry_hash(aoi),'aoi_area_km2':area,
        'source_area_km2_equal_area':projected.area/1e6,'source_vertices':vertices,
        'geometry_role':'SEARCH_ENVELOPE','target_association':'REFERENCE_WATERBODY_SEARCH_ENVELOPE',
        'buffer_m':500,'buffer_crs':'EPSG:6933','period_start':month+'-01','period_end':f'{month}-{end:02d}',
        'collection':'sentinel-2-l2a','processing_method':'open-s2-ndwi-fixed-grid-v2-radiometry',
        'requested_metrics':['classified_water_area_km2','valid_pixel_fraction','water_area_lower_km2','water_area_upper_km2','observed_acquisition_days'],
        'flags':flags,'execution_limits':{'max_aoi_area_km2':2500,'months_per_request':1,'concurrent_jobs':1},
        'publication_gate':['Actual raster processing complete; catalogue entries alone do not count',
            'Retain selected-pixel source lineage, reflectance scale/offset and SCL exclusions',
            'Publish missing pixels/partial coverage and uncertainty, never fill clouds with zero water',
            'Resolve canonical identity before DWH entity attachment; never substitute nearby HPP identity']}


def build(root=ROOT):
    source=root/'output/basin-coverage/hydrolakes-full-connected.geojson'
    raw=source.read_bytes();source_sha=hashlib.sha256(raw).hexdigest()
    features={int(f['properties']['Hylak_id']):f for f in json.loads(raw)['features']}
    scope=json.loads((root/'data/assessment_context/ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
    if KAPSHAGAY not in {m['entity_id'] for m in scope['canonical_members']}:raise ValueError('Reservoir canonical identity missing')
    crosswalk=read_crosswalk()
    basin=shape(json.loads((root/'data/assessment_context/ili_balkhash_connected_basin.geojson').read_text(encoding='utf-8'))['features'][0]['geometry'])
    jobs=[]
    for identifier,month,entity in [(135,m,KAPSHAGAY) for m in ['2025-06','2025-09','2026-06','2026-09']]+[(171603,'2026-09',None),(171556,'2026-09',None)]:
        feature=features[identifier]
        if not basin.intersects(shape(feature['geometry'])):raise ValueError('Source polygon outside reviewed basin')
        job=make_job(feature,month,source_sha,entity)
        if entity:
            # GeoNames point containment and compatible names are candidate
            # evidence, not a published HYLAK_ID-to-canonical-entity crosswalk.
            job['candidate_canonical_entity_id']=entity
            job['canonical_entity_id']=None
            job['entity_crosswalk_status']='CANDIDATE_NAME_AND_POINT_MATCH_REVIEW_REQUIRED'
            job['entity_crosswalk_evidence']={'canonical_coordinate_source':'https://www.geonames.org/1519947',
                'canonical_point':[77.53231,43.80759],
                'point_within_source_polygon':shape(feature['geometry']).covers(Point(77.53231,43.80759)),
                'source_name':feature['properties'].get('Lake_name'),'explicit_published_id_crosswalk':False}
            job['flags'].append('CANONICAL_ENTITY_CROSSWALK_REQUIRED_BEFORE_DWH_INGEST')
            if verified_crosswalk(crosswalk,entity,identifier,scope['boundary']['sha256']):
                job['canonical_entity_id']=entity
                job.pop('candidate_canonical_entity_id',None)
                job['entity_crosswalk_status']='VERIFIED_STABLE_SOURCE_ID'
                job['entity_crosswalk_evidence']=crosswalk
                job['flags'].remove('CANONICAL_ENTITY_CROSSWALK_REQUIRED_BEFORE_DWH_INGEST')
        job['priority_reason']='Paired June/September months compare seasonal and interannual surface extent alongside existing precipitation; no assumed drought/flood event' if entity else 'First bounded China-side reference waterbody observations; unnamed polygon, not a verified hydropower reservoir'
        jobs.append(job)
    existing=json.loads((root/'data/assessment_context/ili_balkhash_satellite_manifest.json').read_text(encoding='utf-8'))
    return {'schema_version':'ili-balkhash-satellite-plan/v1','status':'PLAN_ONLY_NO_NEW_OBSERVATIONS',
        'source_geometry_file_sha256':source_sha,'reviewed_boundary_sha256':scope['boundary']['sha256'],
        'existing_jobs':[{'job_id':j['job_id'],'object_scope':j['object_scope'],'period_start':j['period_start'],'period_end':j['period_end']} for j in existing['jobs']],
        'jobs':jobs,'sensor_readiness':{
            'Sentinel-2':'Existing optical processor and selected-pixel lineage; executable bounded jobs after acquisition.',
            'Sentinel-1':'No configured SAR observation processor found. Requires calibration, terrain correction, speckle/orbit handling and water-classification validation; do not pass SAR through optical NDWI.',
            'JRC':'No configured raster adapter found. Official monthly history supports historical comparison through2024, not new2026 observations; product editions must be retained.',
            'DEM':'No configured DEM-derived water processor found; elevation alone cannot infer observed water storage or turbine head.'},
        'methodology_sources':['https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/S1GRD.html','https://global-surface-water.appspot.com/download'],
        'remaining_gaps':['Bartogay/Bestyubinsk modern reservoir polygons require verified geometry crosswalk',
            'China HPP locations and reservoir footprints require source-reviewed identity; unnamed reference lakes are not substitutes',
            'Whole-basin spatial completeness is not claimed by six targeted requests']}


if __name__=='__main__':
    output=ROOT/'data/assessment_context/ili_balkhash_satellite_plan.json'
    result=build();output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'jobs':len(result['jobs']),'area_month_km2':sum(j['aoi_area_km2'] for j in result['jobs']),'output':str(output)}))
