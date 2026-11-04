"""Versioned declarations for national EO objects, separate from the frozen v1 pilot.

Registry integrity is not independent hydrological/scientific validation.
Reviewed identity declarations must be established by the inventory workflow.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

from shapely.geometry import shape

from .aoi_registry import (
    GEOMETRY_ROLES, INCOMPLETE_EVIDENCE, _canonical_geometry, _validate_source,
)

SCHEMA = 'ai-su-national-open-water-registry/v2'
ENTITY = re.compile(r'ent_[A-Za-z0-9_-]{1,180}\Z')
COMPONENT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,180}\Z')
RESOLUTION_STATES = {'UNASSESSED', 'SUPPORTED_WITH_LIMITATIONS', 'INSUFFICIENT_SPATIAL_RESOLUTION'}
ENTITY_TYPES = {'RIVER', 'LAKE', 'RESERVOIR'}
MAX_REGISTRY_BYTES = 16_000_000


def _sha(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def _geometry(document: dict) -> tuple[dict, str]:
    geometry, checksum = _canonical_geometry(document.get('geometry') or {})
    if document.get('geometry_sha256') != checksum:
        raise ValueError('NATIONAL_GEOMETRY_CHECKSUM_MISMATCH')
    return geometry, checksum


def _name(value: str) -> str:
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().replace('ё', 'е').split())


def build_national_registry(records: list[dict], *, country_boundary: dict, version: str) -> dict:
    if not isinstance(version, str) or not version.strip() or not isinstance(records, list) or not records:
        raise ValueError('NATIONAL_REGISTRY_VERSION_AND_RECORDS_REQUIRED')
    if not isinstance(country_boundary, dict) or country_boundary.get('country_code') != 'KZ':
        raise ValueError('NATIONAL_KAZAKHSTAN_BOUNDARY_REQUIRED')
    country = deepcopy(country_boundary)
    country['source'] = _validate_source(country.get('source'))
    if country['source']['evidence_geometry_kind'] != 'COUNTRY_BOUNDARY':
        raise ValueError('NATIONAL_COUNTRY_BOUNDARY_EVIDENCE_REQUIRED')
    country['geometry'], country_sha = _geometry(country)
    boundary = shape(country['geometry'])
    seen_entities, seen_components, validated = set(), set(), []
    for value in records:
        if not isinstance(value, dict):
            raise ValueError('NATIONAL_RECORD_INVALID')
        row = deepcopy(value)
        entity = row.get('entity_id')
        if not isinstance(entity, str) or not ENTITY.fullmatch(entity) or entity in seen_entities:
            raise ValueError('NATIONAL_ENTITY_ID_INVALID_OR_DUPLICATED')
        seen_entities.add(entity)
        if row.get('entity_type') not in ENTITY_TYPES:
            raise ValueError('NATIONAL_WATER_ENTITY_TYPE_REQUIRED')
        if not isinstance(row.get('label'), str) or not row['label'].strip():
            raise ValueError('NATIONAL_ENTITY_LABEL_REQUIRED')
        aliases = row.get('aliases', [])
        if not isinstance(aliases, list) or any(not isinstance(item, str) or not item.strip() for item in aliases):
            raise ValueError('NATIONAL_ALIASES_INVALID')
        row['aliases'] = sorted(set(aliases))
        binding = row.get('canonical_binding')
        if (not isinstance(binding, dict) or binding.get('entity_id') != entity
                or binding.get('status') != 'REVIEWED_SOURCE_BINDING'):
            raise ValueError('NATIONAL_REVIEWED_CANONICAL_BINDING_REQUIRED')
        binding['source'] = _validate_source(binding.get('source'))
        if binding['source']['evidence_geometry_kind'] != 'IDENTITY_BINDING':
            raise ValueError('NATIONAL_IDENTITY_BINDING_EVIDENCE_REQUIRED')
        resolution = row.get('resolution_suitability')
        if not isinstance(resolution, dict) or resolution.get('status') not in RESOLUTION_STATES:
            raise ValueError('NATIONAL_RESOLUTION_ASSESSMENT_REQUIRED')
        if resolution['status'] != 'UNASSESSED' and not str(resolution.get('assessment_note') or '').strip():
            raise ValueError('NATIONAL_RESOLUTION_EVIDENCE_REQUIRED')
        components = row.get('components')
        if not isinstance(components, list) or not components:
            raise ValueError('NATIONAL_ANALYSIS_COMPONENT_REQUIRED')
        for component in components:
            if not isinstance(component, dict):
                raise ValueError('NATIONAL_COMPONENT_INVALID')
            identity = component.get('component_id')
            if not isinstance(identity, str) or not COMPONENT.fullmatch(identity) or identity in seen_components:
                raise ValueError('NATIONAL_COMPONENT_ID_INVALID_OR_DUPLICATED')
            seen_components.add(identity)
            if component.get('geometry_role') not in GEOMETRY_ROLES:
                raise ValueError('NATIONAL_COMPONENT_GEOMETRY_ROLE_INVALID')
            component['source'] = _validate_source(component.get('source'))
            complete = component.get('complete_reference_geometry')
            if type(complete) is not bool:
                raise ValueError('NATIONAL_COMPLETENESS_DECLARATION_REQUIRED')
            evidence = component['source']['evidence_geometry_kind'].upper()
            if complete and (evidence in INCOMPLETE_EVIDENCE or component['geometry_role'] == 'SEARCH_ENVELOPE'):
                raise ValueError('NATIONAL_INCOMPLETE_EVIDENCE_CANNOT_BE_COMPLETE')
            if not str(component.get('method') or '').strip():
                raise ValueError('NATIONAL_COMPONENT_METHOD_REQUIRED')
            limitations = component.get('limitations')
            if not isinstance(limitations, list) or not limitations or any(not isinstance(x, str) or not x.strip() for x in limitations):
                raise ValueError('NATIONAL_COMPONENT_LIMITATIONS_REQUIRED')
            component['geometry'], _ = _geometry(component)
            if not boundary.covers(shape(component['geometry'])):
                raise ValueError('NATIONAL_COMPONENT_OUTSIDE_COUNTRY_BOUNDARY')
            clip = component.get('country_clip')
            if not isinstance(clip, dict) or clip.get('country_code') != 'KZ' or clip.get('boundary_sha256') != country_sha:
                raise ValueError('NATIONAL_COUNTRY_CLIP_CHECKSUM_MISMATCH')
            component['canonical_entity_id'] = entity
            component['object_scope'] = 'KAZAKHSTAN_' + row['entity_type']
        row['components'] = sorted(components, key=lambda item: item['component_id'])
        row['country_code'] = 'KZ'
        validated.append(row)
    payload = {'schema': SCHEMA, 'registry_version': version.strip(), 'country_boundary': country,
               'records': sorted(validated, key=lambda row: row['entity_id']),
               'scientific_validation': 'COMPUTED_UNVALIDATED'}
    return {**payload, 'payload_sha256': _sha(payload)}


def load_national_registry(path: Path) -> dict:
    path = Path(path)
    if path.stat().st_size > MAX_REGISTRY_BYTES:
        raise ValueError('NATIONAL_REGISTRY_SIZE_LIMIT')
    payload = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload, dict) or payload.get('schema') != SCHEMA:
        raise ValueError('NATIONAL_REGISTRY_SCHEMA_INVALID')
    checksum = payload.get('payload_sha256')
    if checksum != _sha({key: value for key, value in payload.items() if key != 'payload_sha256'}):
        raise ValueError('NATIONAL_REGISTRY_CHECKSUM_MISMATCH')
    validated = build_national_registry(payload.get('records'), country_boundary=payload.get('country_boundary'),
                                        version=payload.get('registry_version'))
    if validated['payload_sha256'] != checksum:
        raise ValueError('NATIONAL_REGISTRY_NONCANONICAL_PAYLOAD')
    return validated


def load_configured_registry() -> dict | None:
    """Load the deployment-owned registry; request parameters never select its path."""
    configured = os.environ.get('AI_SU_NATIONAL_EO_REGISTRY')
    default = Path(__file__).resolve().parents[1] / 'resources' / 'national-open-water' / 'registry.json'
    path = Path(configured).expanduser() if configured else default
    if not path.exists():
        if configured:
            raise ValueError('NATIONAL_CONFIGURED_REGISTRY_UNAVAILABLE')
        return None
    if path.is_symlink() or not path.is_file():
        raise ValueError('NATIONAL_CONFIGURED_REGISTRY_INVALID')
    return load_national_registry(path)


def resolve_registry_entity(registry: dict, query: str) -> dict:
    if not isinstance(query, str) or not query.strip() or len(query) > 200:
        raise ValueError('NATIONAL_ENTITY_QUERY_INVALID')
    exact = [row for row in registry['records'] if row['entity_id'] == query]
    matches = exact or [row for row in registry['records']
                        if _name(query) in {_name(row['label']), *(_name(x) for x in row['aliases'])}]
    if len(matches) == 1:
        return {'state': 'RESOLVED', 'record': deepcopy(matches[0])}
    return {'state': 'AMBIGUOUS' if matches else 'NOT_REGISTERED',
            'candidates': [{'entity_id': row['entity_id'], 'label': row['label']} for row in matches]}


def registered_geometry(registry: dict, entity_id: str, component_id: str, checksum: str) -> dict:
    """Exact read-only AOI lookup; never substitute another entity or revision."""
    validated = build_national_registry(registry.get('records'),country_boundary=registry.get('country_boundary'),
                                        version=registry.get('registry_version'))
    if validated != registry:
        raise ValueError('NATIONAL_REGISTRY_CHECKSUM_MISMATCH')
    for row in validated['records']:
        if row['entity_id'] != entity_id: continue
        for component in row['components']:
            if component['component_id'] == component_id and component['geometry_sha256'] == checksum:
                return deepcopy(component)
    raise LookupError('MATCHING_ANALYSIS_ZONE_NOT_AVAILABLE')
