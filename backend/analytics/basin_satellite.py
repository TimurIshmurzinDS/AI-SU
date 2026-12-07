"""Bounded public read projection for reviewed reference/canonical satellite series."""
import json
import re
from .assessment_evidence import _Reader
from .basin_linkage import SCOPE_ID
from .basin_scope import config,load_scope,DEFAULT_SCOPE, LEGACY_SCOPE

METRICS=('state','water_area_km2','water_area_lower_km2','water_area_upper_km2',
    'valid_pixel_fraction','unknown_area_km2','aoi_area_km2','quality_flags',
    'observed_acquisition_days','target_association_state')
PROOF=('period_start','period_end','scientific_validation','plan_sha256','result_sha256',
    'publication_sha256','catalogue_sha256','source_geometry_sha256','reference_source_sha256',
    'boundary_sha256','spatial_semantics','temporal_semantics','method_version')


def basin_satellite(reference_feature_id=None,limit=50,offset=0,engine=None,*,scope_id=DEFAULT_SCOPE):
    config(scope_id)
    if scope_id!=LEGACY_SCOPE:load_scope(scope_id)
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('Invalid limit')
    if type(offset) is not int or not 0<=offset<=100000:raise ValueError('Invalid offset')
    if reference_feature_id is not None and not re.fullmatch(r'HydroLAKES:[0-9]{1,12}',reference_feature_id):
        raise ValueError('Invalid HydroLAKES reference ID')
    owned=engine is None
    if owned:
        from .service import engine as create_engine
        engine=create_engine()
    try:
        reader=_Reader(engine)
        where='scope_id=:scope'
        params={'scope':scope_id,'limit':limit+1,'offset':offset,'ref':reference_feature_id}
        if reference_feature_id is not None:where+=' AND reference_feature_id=:ref'
        counts=reader.rows('basin_satellite_count',f'SELECT count(*) AS n FROM reviewed_basin_satellite_month WHERE {where}',params)
        rows=reader.rows('basin_satellite_series',f'''SELECT job_id,month,reference_feature_id,canonical_entity_id,metadata_json
            FROM reviewed_basin_satellite_month WHERE {where}
            ORDER BY reference_feature_id,month,job_id LIMIT :limit OFFSET :offset''',params)
        months=[]
        for row in rows[:limit]:
            meta=row.pop('metadata_json');meta=json.loads(meta) if isinstance(meta,str) else meta
            month=meta['published_month']
            months.append({**row,'metrics':{k:month.get(k) for k in METRICS},
                'provenance':{k:meta.get(k) for k in PROOF},
                'sources':[{k:s.get(k) for k in ('scene_id','source_url','provider','acquisition_datetime',
                    'selected_pixels','metadata_sha256')} for s in meta.get('selected_sources',[]) if s.get('selected_pixels',0)>0]})
        return {'status':'unavailable' if reader.unavailable else 'ok','scope_id':scope_id,
            'count':counts[0]['n'] if counts else None,'months':months,'limit':limit,'offset':offset,
            'has_more':len(rows)>limit,'unavailable_sections':reader.unavailable,
            'limitations':['COMPUTED_UNVALIDATED','MONTHLY_COMPOSITE_NOT_SINGLE_DATE',
                'REFERENCE_ONLY_WHEN_CANONICAL_ENTITY_ID_NULL','WATER_AREA_NOT_STORAGE_DISCHARGE_OR_POWER']}
    finally:
        if owned:engine.dispose()
