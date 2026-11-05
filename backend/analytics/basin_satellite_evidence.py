"""Public, bounded exact-canonical evidence from reviewed basin satellite jobs."""
import json


def append_basin_satellite_evidence(reader,result,entity_id):
    rows=reader.rows('basin_satellite_months','''SELECT job_id,month,reference_feature_id,metadata_json
        FROM reviewed_basin_satellite_month WHERE canonical_entity_id=:id
        ORDER BY month DESC,job_id LIMIT :limit''',{'id':entity_id,'limit':201},optional=True)
    known={s['asset_id'] for s in result['sources']}
    for row in rows:
        meta=row['metadata_json'];meta=json.loads(meta) if isinstance(meta,str) else meta
        month=meta['published_month'];identifier=f"basin-satellite:{row['job_id']}:{row['month']}"
        refs=[]
        for s in meta.get('selected_sources',[]):
            if s.get('selected_pixels',0)<=0:continue
            source='satellite-scene:'+s['scene_id']
            refs.append({'asset_id':source,'scene_id':s['scene_id'],'metadata_sha256':s.get('metadata_sha256')})
            if source not in known:
                result['sources'].append({'asset_id':source,'source_id':s['scene_id'],'source_url':s.get('source_url'),
                    'publisher':s.get('provider'),'publication_date':s.get('acquisition_datetime'),
                    'sha256':s.get('metadata_sha256'),'hash_scope':'archived_scene_metadata'})
                known.add(source)
            result['relations'].append({'id':identifier+':derived:'+s['scene_id'],'subject_id':identifier,
                'object_id':source,'predicate':'DERIVED_FROM','kind':'COMPUTED',
                'verification_status':'ARCHIVED_SELECTED_PIXEL_ASSOCIATION','selected_pixels':s['selected_pixels'],'depends_on':[]})
        public={k:meta.get(k) for k in ('plan_sha256','result_sha256','publication_sha256','catalogue_sha256',
            'source_geometry_sha256','source_file_sha256','reference_source_sha256','boundary_sha256',
            'scientific_validation','spatial_semantics','temporal_semantics','method_version')}
        public.update({k:month.get(k) for k in ('aoi_area_km2','water_area_lower_km2','water_area_upper_km2',
            'valid_pixel_fraction','unknown_area_km2','observed_acquisition_days','target_association','target_association_state')})
        public.update(job_id=row['job_id'],reference_feature_id=row['reference_feature_id'])
        limitations=['COMPUTED_UNVALIDATED','WATER_AREA_NOT_STORAGE_DISCHARGE_OR_POWER',
            'REFERENCE_SEED_CONNECTED_WATER_WITHIN_BUFFERED_AOI','MONTHLY_COMPOSITE_NOT_SINGLE_DATE']+list(month.get('quality_flags') or [])
        if not refs:limitations.append('SOURCE_REFERENCE_UNAVAILABLE')
        result['records'].append({'evidence_id':identifier,'entity_id':entity_id,'metric':'satellite_water_area',
            'value':month.get('water_area_km2'),'unit':'km2','unit_status':'COMPUTED_UNIT_PRESENT',
            'temporal_basis':'MONTHLY_PIXEL_COMPOSITE','period':{'start':meta['period_start'],'end':meta['period_end'],'resolution':'month'},
            'metadata':public,'provenance':refs,'limitations':limitations})
