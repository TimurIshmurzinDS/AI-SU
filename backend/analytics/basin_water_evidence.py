"""Bounded exact-entity official water evidence, preserving units and limitations."""
import json


def append_basin_water_evidence(reader, result, entity_id):
    known={s['asset_id'] for s in result['sources']}
    sections=[('basin_water_levels',"f.metric='water_level'"),
              ('basin_water_monthly',"f.metric<>'water_level' AND f.temporal_resolution LIKE 'MONTHLY_%'"),
              ('basin_water_annual',"f.metric<>'water_level' AND f.temporal_resolution LIKE 'ANNUAL_%'")]
    for name,where in sections:
        rows=reader.rows(name,'''SELECT f.*,s.url,s.sha256,s.retrieved_at,s.publisher,s.document_title
            FROM fact_basin_water_resource f LEFT JOIN basin_water_source s ON s.source_id=f.source_id
            WHERE f.entity_id=:id AND '''+where+''' ORDER BY f.period_start DESC,f.evidence_id LIMIT :limit''',
            {'id':entity_id,'limit':201},optional=True)
        for row in rows:
            metadata=row['metadata_json']
            if isinstance(metadata,str): metadata=json.loads(metadata)
            limitations=list(metadata.get('quality_flags') or [])
            if 'NOT_CLOSED_BUDGET' in limitations:
                metadata = {**metadata, 'closed_water_budget_eligible': False}
            if row['metric']=='water_level': limitations.append('ABSOLUTE_BALTIC_DATUM_NOT_STATION_RELATIVE_LEVEL')
            if row['metric']!='water_level': limitations.append('ANNUAL_AND_MONTHLY_RECORDS_OVERLAP')
            if not row.get('url'): limitations.append('SOURCE_REFERENCE_UNAVAILABLE')
            source_id=row['source_id']
            result['records'].append({'evidence_id':row['evidence_id'],'entity_id':entity_id,
                'metric':row['metric'],'value':row['value_numeric'],'unit':row['unit'],
                'unit_status':'SOURCE_UNIT_PRESENT','raw_value':row['value_numeric'],'raw_unit':row['unit'],
                'temporal_basis':row['evidence_basis'],'spatial_scope':row['spatial_scope'],
                'period':{'start':row['period_start'],'end':row['period_end'],'resolution':row['temporal_resolution']},
                'provenance':[{'asset_id':source_id,'source_id':source_id,'source_locator':row['source_locator']}],
                'metadata':metadata,'limitations':limitations})
            if source_id not in known and row.get('url'):
                result['sources'].append({'asset_id':source_id,'source_id':source_id,'source_url':row['url'],
                    'sha256':row['sha256'],'retrieved_at':row['retrieved_at'],'publisher':row['publisher'],
                    'original_filename':row['document_title'],'metadata_origin':'basin_water_source'})
                known.add(source_id)
