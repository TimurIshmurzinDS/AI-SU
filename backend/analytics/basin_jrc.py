"""Read exact JRC historical coverage without substituting no-data for dry land."""
import calendar
import json
import re
from .assessment_evidence import _Reader,LIMIT
from .basin_scope import config,load_scope,DEFAULT_SCOPE, LEGACY_SCOPE

SCOPE='ili-balkhash-connected-v1'
LIMITATIONS=['HISTORICAL_JRC_NOT_CURRENT_2026','NO_OBSERVATIONS_NOT_ZERO_WATER',
    'PIXEL_CENTRE_BOUNDARY_NOT_FRACTIONAL','CLASSIFIED_WATER_NOT_STORAGE_FLOW_OR_CAUSAL_IMPACT']


def _meta(value):return json.loads(value) if isinstance(value,str) else value or {}


def _public_row(row):
    row=dict(row);meta=_meta(row.pop('metadata_json'))
    result={k:v for k,v in row.items() if k in {'scope_id','zone_id','reference_feature_id','month','dataset_version',
        'geometry_sha256','grid_area_km2','observed_area_km2','no_observation_area_km2',
        'observed_water_area_km2','observed_dry_area_km2','observed_area_fraction'}}
    result['quality_state']='NO_OBSERVATIONS' if not row['observed_area_km2'] else 'PARTIAL_OBSERVATIONS' if row['no_observation_area_km2']>0 else 'FULL_GRID_OBSERVED'
    result['sources']=[{k:s.get(k) for k in ('source_url','sha256','bytes','last_modified')}
        for s in meta.get('sources',[]) if s.get('month',row['month'])==row['month']]
    result['provenance']={k:meta.get(k) for k in ('method','boundary_sha256','zones_sha256',
        'reference_source_sha256','source_polygon_artifact_sha256','spatial_semantics','zone_type',
        'boundary_weighting','guide_url','guide_locator','overlap_policy')}
    result['causal_inference_allowed']=False
    return result


def basin_jrc(zone_id=None,month=None,reference_feature_id=None,limit=50,offset=0,engine=None,*,scope_id=DEFAULT_SCOPE):
    selected=config(scope_id)
    if scope_id!=LEGACY_SCOPE:load_scope(scope_id)
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('Invalid limit')
    if type(offset) is not int or not 0<=offset<=100000:raise ValueError('Invalid offset')
    if zone_id is not None and reference_feature_id is not None:raise ValueError('Zone and waterbody selectors are mutually exclusive')
    if month is not None and (not isinstance(month,str) or not re.fullmatch(r'202[234]-(0[1-9]|1[0-2])',month)):
        raise ValueError('JRC month must be within 2022-2024')
    if zone_id is not None and (not isinstance(zone_id,str) or not re.fullmatch(re.escape(selected.basin_zone_id)+r'|407[0-9]{7}|balkhash-alakol-kz-v1:management-residual',zone_id)):
        raise ValueError('Invalid L7 or full-basin zone ID')
    if reference_feature_id is not None and (not isinstance(reference_feature_id,str) or not re.fullmatch(r'HydroLAKES:[0-9]{1,12}',reference_feature_id)):
        raise ValueError('Invalid HydroLAKES reference ID')
    waterbody=reference_feature_id is not None
    table='reviewed_basin_jrc_waterbody' if waterbody else 'reviewed_basin_jrc_month'
    column='reference_feature_id' if waterbody else 'zone_id'
    selector=reference_feature_id if waterbody else zone_id or selected.basin_zone_id
    owned=engine is None
    if owned:
        from .service import engine as create_engine
        engine=create_engine()
    try:
        reader=_Reader(engine);params={'scope':scope_id,'selector':selector,'month':month,'limit':limit+1,'offset':offset}
        where=f'scope_id=:scope AND {column}=:selector'
        if month is not None:where+=' AND month=:month'
        counts=reader.rows('jrc_count',f'SELECT count(*) AS n FROM {table} WHERE {where}',params)
        rows=reader.rows('jrc_rows',f'SELECT * FROM {table} WHERE {where} ORDER BY month,{column},dataset_version LIMIT :limit OFFSET :offset',params)
        return {'status':'unavailable' if reader.unavailable else 'ok','scope_id':scope_id,
            'zone_type':'HYDROLAKES_HISTORICAL_REFERENCE_POLYGON' if waterbody else 'FULL_BASIN' if selector==selected.basin_zone_id else 'L7_SUBBASIN',
            'selector':selector,'count':counts[0]['n'] if counts else None,'rows':[_public_row(r) for r in rows[:limit]],
            'has_more':len(rows)>limit,'limit':limit,'offset':offset,'unavailable_sections':reader.unavailable,
            'causal_inference_allowed':False,'limitations':LIMITATIONS+(['HISTORICAL_REFERENCE_POLYGON_NOT_CURRENT_WATERBODY_EXTENT','DO_NOT_SUM_OVERLAPPING_POLYGONS'] if waterbody else [])}
    finally:
        if owned:engine.dispose()


def append_basin_jrc_evidence(reader,result,entity_id):
    rows=reader.rows('jrc_waterbody_records','''SELECT w.*,b.evidence_json AS bridge_evidence,
        b.edge_sha256 AS canonical_bridge_sha256 FROM reviewed_basin_jrc_waterbody w
        JOIN bridge_reviewed_basin_topology b ON b.scope_id=w.scope_id AND b.object_id=w.reference_feature_id
        AND b.predicate='SOURCE_ID_HAS_REFERENCE_GEOMETRY' WHERE w.scope_id=:scope AND b.subject_id=:id
        ORDER BY w.month DESC,w.reference_feature_id,w.dataset_version LIMIT :limit''',
        {'scope':SCOPE,'id':entity_id,'limit':LIMIT+1},optional=True)
    known={s['asset_id'] for s in result['sources']}
    for row in rows:
        raw=_meta(row['metadata_json']);bridge=_meta(row['bridge_evidence'])
        if bridge.get('match_method')!='STABLE_HYDROLAKES_ID' or bridge.get('source_sha256')!=raw.get('reference_source_sha256'):
            continue
        public=_public_row(row);refs=[]
        for source in public['sources']:
            asset='jrc-tile:'+source['sha256']
            refs.append({'asset_id':asset,'source_url':source['source_url'],'sha256':source['sha256']})
            if asset not in known:
                result['sources'].append({'asset_id':asset,'source_id':'JRC-GSW-v1.5',**source,
                    'publisher':'European Commission Joint Research Centre','dataset':'Monthly Water History v1.5'})
                known.add(asset)
        year,month=map(int,row['month'].split('-'))
        result['records'].append({'evidence_id':f"jrc-waterbody:{row['reference_feature_id']}:{row['month']}:{row['dataset_version']}",
            'entity_id':entity_id,'metric':'satellite_water_area_within_reference_polygon',
            'value':row['observed_water_area_km2'],'unit':'km2','unit_status':'SOURCE_CLASS_DERIVED_AREA',
            'period':{'start':f'{year}-{month:02d}-01','end':f'{year}-{month:02d}-{calendar.monthrange(year,month)[1]}','resolution':'month'},
            'temporal_basis':'JRC_MONTHLY_WATER_CLASSIFICATION','provenance':refs,
            'metadata':{**public,'canonical_bridge_sha256':row['canonical_bridge_sha256'],
                'dataset':'JRC-GSW-v1.5','spatial_semantics':'WITHIN_HISTORICAL_REFERENCE_POLYGON_NOT_CURRENT_EXTENT'},
            'limitations':LIMITATIONS+['COMPUTED_UNVALIDATED','HISTORICAL_REFERENCE_POLYGON_NOT_SENTINEL_BUFFERED_AOI']+
                (['NO_OBSERVATIONS'] if public['quality_state']=='NO_OBSERVATIONS' else [])})
