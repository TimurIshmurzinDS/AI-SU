"""Exact calendar-month evidence pairing, without statistical or causal inference."""
import calendar
from datetime import date
import json
import re

from .assessment_evidence import _Reader


def _month(start, end):
    try:
        first = date.fromisoformat(str(start))
        last = date.fromisoformat(str(end))
        if first.day == 1 and last == date(first.year, first.month, calendar.monthrange(first.year, first.month)[1]):
            return first.strftime('%Y-%m')
    except (ValueError, TypeError):
        pass
    return None


def water_satellite_pairs(entity_id, engine=None):
    if not isinstance(entity_id,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}',entity_id):
        raise ValueError('Invalid canonical entity ID')
    owned = engine is None
    if engine is None:
        from .service import engine as get_engine
        engine = get_engine()
    try:
        return _read_pairs(entity_id, engine)
    finally:
        if owned:
            engine.dispose()


def _read_pairs(entity_id, engine):
    reader = _Reader(engine)
    params = {'id':entity_id, 'limit':201}
    levels = reader.rows('water_levels', '''SELECT f.evidence_id,f.value_numeric,f.unit,
        f.period_start,f.period_end,f.temporal_resolution,f.spatial_scope,f.source_id,f.source_locator,
        s.url,s.sha256 FROM fact_basin_water_resource f
        LEFT JOIN basin_water_source s ON s.source_id=f.source_id
        WHERE f.entity_id=:id AND f.metric='water_level' AND f.unit='m_Baltic'
        AND f.temporal_resolution IN ('MONTHLY_MEAN','month')
        ORDER BY f.period_start DESC,f.evidence_id LIMIT :limit''', params, optional=True)
    satellite = reader.rows('satellite_months', '''SELECT job_id,month,metadata_json
        FROM reviewed_basin_satellite_month WHERE canonical_entity_id=:id
        ORDER BY month DESC,job_id LIMIT :limit''', params, optional=True)
    by_month = {}
    for row in levels:
        month = _month(row['period_start'],row['period_end'])
        if month:
            by_month.setdefault(month,[]).append({
                'evidence_id':row['evidence_id'],'metric':'water_level','value':row['value_numeric'],
                'unit':row['unit'],'vertical_datum':'Baltic height system','spatial_scope':row['spatial_scope'],
                'temporal_basis':row['temporal_resolution'],
                'period':{'start':row['period_start'],'end':row['period_end']},
                'source':{'source_id':row['source_id'],'source_url':row['url'],
                          'sha256':row['sha256'],'source_locator':row['source_locator']}})
    pairs = []
    invalid = 0
    for row in satellite:
        try:
            meta = row['metadata_json']
            meta = json.loads(meta) if isinstance(meta,str) else meta
            month = _month(meta.get('period_start'),meta.get('period_end'))
            published = meta['published_month']
            if not month or month != row['month'] or not isinstance(published,dict):
                invalid += 1
                continue
        except (ValueError,TypeError,KeyError,AttributeError):
            invalid += 1
            continue
        if month not in by_month:
            continue
        public = {key:published.get(key) for key in ('water_area_km2','water_area_lower_km2',
            'water_area_upper_km2','aoi_area_km2','valid_pixel_fraction','unknown_area_km2',
            'observed_acquisition_days','quality_flags','quality_state','target_association','target_association_state')}
        public.update({key:meta.get(key) for key in ('method_version','result_sha256',
            'scientific_validation','spatial_semantics','temporal_semantics')})
        public.update(job_id=row['job_id'],unit='km2',period={'start':meta['period_start'],'end':meta['period_end']},
                      temporal_basis='MONTHLY_PIXEL_COMPOSITE')
        public['selected_sources'] = [{key:source.get(key) for key in
            ('scene_id','provider','acquisition_datetime','source_url','metadata_sha256','selected_pixels')}
            for source in meta.get('selected_sources',[]) if isinstance(source,dict) and source.get('selected_pixels',0)>0]
        pairs.append({'entity_id':entity_id,'month':month,'water_levels':by_month[month],
            'satellite':public,'pairing_basis':'EXACT_CANONICAL_ENTITY_AND_CALENDAR_MONTH',
            'simultaneous_acquisition':False})
    gaps = []
    if not pairs:
        gaps.append({'code':'NO_EXACT_ENTITY_MONTH_PAIRS','message':'No published satellite composite and absolute monthly water level share an exact canonical entity and full calendar month.'})
    if invalid:
        gaps.append({'code':'INVALID_SATELLITE_MONTH_METADATA','count':invalid})
    return {'entity_id':entity_id,'status':'partial' if reader.optional_unavailable or reader.truncated else 'ok',
        'pairs':pairs,'coverage':{'pair_count':len(pairs),'water_level_records_read':len(levels),
        'satellite_months_read':len(satellite),'truncated':reader.truncated,
        'unavailable_sections':reader.optional_unavailable},'gaps':gaps,
        'pairing_basis':'EXACT_CANONICAL_ENTITY_AND_CALENDAR_MONTH','simultaneous_acquisition':False,
        'causal_inference_allowed':False,'correlation_computed':False,'volume_regression_allowed':False,
        'limitations':['MONTHLY_MEAN_LEVEL_VS_MULTI_DATE_PIXEL_COMPOSITE',
            'SECTION_LEVELS_RETAIN_THEIR_SPATIAL_SCOPE','CLASSIFIED_WATER_AREA_IS_NOT_STORAGE_VOLUME',
            'COMPUTED_SATELLITE_AREA_NOT_INDEPENDENTLY_VALIDATED']}
