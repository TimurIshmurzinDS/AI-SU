"""Read-only national EO onboarding inventory; evidence gaps never become jobs."""
from __future__ import annotations

import re
from typing import Callable

from shapely.geometry import shape

from .national_registry import ENTITY, RESOLUTION_STATES


def inventory_entities(entity_ids: list[str], *, entity_reader: Callable,
                       spatial_reader: Callable) -> dict:
    if (not isinstance(entity_ids, list) or not 1 <= len(entity_ids) <= 200
            or len(set(entity_ids)) != len(entity_ids)
            or any(not isinstance(value, str) or not ENTITY.fullmatch(value) for value in entity_ids)):
        raise ValueError('NATIONAL_INVENTORY_ENTITY_IDS_INVALID')
    records = []
    for entity_id in entity_ids:
        row = {'entity_id': entity_id, 'state': 'BLOCKED', 'blockers': [], 'geometry_candidates': []}
        records.append(row)
        try:
            entity = entity_reader(entity_id)
        except Exception as exc:
            row.update(blockers=['CANONICAL_SOURCE_UNAVAILABLE'], error_type=type(exc).__name__)
            continue
        if not entity:
            row['blockers'] = ['CANONICAL_ENTITY_NOT_FOUND']
            continue
        if entity.get('entity_id') != entity_id or str(entity.get('entity_type')).upper() not in {'RIVER','LAKE','RESERVOIR'}:
            row['blockers'] = ['CANONICAL_WATER_ENTITY_MISMATCH']
            continue
        row.update(label=entity.get('canonical_name') or entity.get('label'),
                   entity_type=str(entity['entity_type']).upper())
        metadata = entity.get('metadata') or {}
        if metadata.get('canonical_redirect_to'):
            row['blockers'].append('CANONICAL_ENTITY_REDIRECT_REQUIRES_RESOLUTION')
        if metadata.get('country') not in {'Kazakhstan','KZ'} and entity.get('country_code') != 'KZ':
            row['blockers'].append('COUNTRY_MEMBERSHIP_UNCONFIRMED')
        binding = entity.get('canonical_binding') or {}
        if binding.get('entity_id') != entity_id or binding.get('status') != 'REVIEWED_SOURCE_BINDING':
            row['blockers'].append('REVIEWED_CANONICAL_BINDING_REQUIRED')
        try:
            candidates = spatial_reader(entity_id)
        except Exception as exc:
            row['blockers'].append('SPATIAL_SOURCE_UNAVAILABLE')
            row['spatial_error_type'] = type(exc).__name__
            candidates = []
        for candidate in candidates or []:
            linked = candidate.get('canonical_entity_id') or str(candidate.get('canonical_entity_iri') or '').removeprefix(
                'https://aiforenergy.kz/id/entity/')
            if (linked != entity_id or candidate.get('validation_status') != 'VALIDATED'
                    or candidate.get('geometry_role') not in {'PHYSICAL_GEOMETRY','EO_ANALYSIS_ZONE'}):
                continue
            checksum = candidate.get('source_checksum')
            if not isinstance(checksum, str) or not re.fullmatch(r'[0-9a-f]{64}', checksum):
                continue
            try:
                geometry = shape(candidate.get('geometry') or {})
            except (TypeError, ValueError):
                continue
            allowed = {'LineString','MultiLineString','Polygon','MultiPolygon'} if row['entity_type'] == 'RIVER' else {'Polygon','MultiPolygon'}
            if geometry.geom_type not in allowed or geometry.is_empty or not geometry.is_valid:
                continue
            row['geometry_candidates'].append({
                'spatial_id': candidate.get('spatial_id'), 'geometry_type': geometry.geom_type,
                'bounds': list(geometry.bounds), 'source_checksum': checksum,
                'geometry_role': candidate['geometry_role'],
                'source_line_complete': candidate.get('source_line_complete') is True,
                'complete_reference_geometry': candidate.get('complete_reference_geometry') is True,
            })
        if not row['geometry_candidates']:
            row['blockers'].append('NO_SOURCE_BACKED_ANALYSIS_GEOMETRY')
        elif not any(item['source_line_complete'] or item['complete_reference_geometry'] for item in row['geometry_candidates']):
            row['blockers'].append('GEOMETRY_COMPLETENESS_UNCONFIRMED')
        resolution = entity.get('resolution_suitability') or {'status':'UNASSESSED'}
        row['resolution_suitability'] = resolution
        if resolution.get('status') == 'INSUFFICIENT_SPATIAL_RESOLUTION':
            row['blockers'].append('INSUFFICIENT_SPATIAL_RESOLUTION')
        elif resolution.get('status') not in RESOLUTION_STATES or resolution.get('status') == 'UNASSESSED':
            row['blockers'].append('RESOLUTION_SUITABILITY_UNASSESSED')
        if not row['blockers']:
            row['state'] = 'READY_FOR_REGISTRY_REVIEW'
    return {'schema':'ai-su-national-eo-inventory/v1', 'records':records,
            'processing_jobs_started':0, 'scientific_validation':'COMPUTED_UNVALIDATED',
            'registry_entries_published':0}
