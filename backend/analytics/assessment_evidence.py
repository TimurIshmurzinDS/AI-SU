"""Bounded, read-only canonical evidence dossiers; associations never imply impact."""
from __future__ import annotations

import calendar
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError

LIMIT = 200
SCHEMA_VERSION = '1.0'
EVIDENCE_ROOT = Path(__file__).resolve().parents[2] / 'AI-For-Energy-parser/storage/evidence'


def _asset_metadata(asset_id):
    """Read only the first bounded metadata line from the known extraction store."""
    if not re.fullmatch(r'asset_[a-f0-9]{32}', asset_id):
        return None
    path = EVIDENCE_ROOT / asset_id / 'evidence.jsonl'
    try:
        if not path.resolve().is_relative_to(EVIDENCE_ROOT.resolve()):
            return None
        with path.open(encoding='utf-8') as handle:
            line = handle.readline(65537)
        if len(line) > 65536:
            return None
        record = json.loads(line)
        content = record.get('content') or {}
        if record.get('kind') != 'metadata' or record.get('asset_id') != asset_id or content.get('asset_id') != asset_id:
            return None
        result = {key: content.get(key) for key in ('asset_id','source_name','original_filename','source_url','publication_date','sha256')}
        result['metadata_origin'] = 'extracted_asset_metadata'
        return result
    except (OSError, ValueError, TypeError):
        return None


def _json(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json(v) for v in value]
    return value


def _metadata(value):
    if isinstance(value, dict):
        return value
    try:
        result = json.loads(value or '{}')
        return result if isinstance(result, dict) else {}
    except (ValueError, TypeError):
        return {}


class _Reader:
    def __init__(self, engine):
        self.engine = engine
        self.unavailable = []
        self.truncated = []

    def rows(self, section, sql, params=None, *, expanding=(), bounded=True):
        statement = text(sql)
        for name in expanding:
            statement = statement.bindparams(bindparam(name, expanding=True))
        try:
            # Independent read transactions let unavailable optional tables fail safely.
            with self.engine.connect() as connection:
                if connection.dialect.name == 'postgresql':
                    connection.execute(text("SET LOCAL statement_timeout = '8000ms'"))
                result = [_json(dict(row)) for row in connection.execute(statement, params or {}).mappings()]
            if bounded and len(result) > LIMIT:
                self.truncated.append(section)
                return result[:LIMIT]
            return result
        except SQLAlchemyError:
            self.unavailable.append(section)
            return []


def _base():
    return {'schema_version': SCHEMA_VERSION, 'generated_at': datetime.now(timezone.utc).isoformat(),
            'status': 'ok', 'causal_inference_allowed': False}


def _period(year=None, quarter=None, observed=None):
    if observed:
        return {'start': str(observed), 'end': str(observed), 'resolution': 'day'}
    if year:
        month = (int(quarter) - 1) * 3 + 1 if quarter else 1
        end_month = month + 2 if quarter else 12
        return {'start': f'{year}-{month:02d}-01',
                'end': f'{year}-{end_month:02d}-{calendar.monthrange(int(year), end_month)[1]}',
                'resolution': 'quarter' if quarter else 'year'}
    return {'start': None, 'end': None, 'resolution': 'unknown'}


def _source(row):
    return {k: row[k] for k in ('source_name', 'source_sheet', 'source_row', 'source_asset_id',
                               'source_table_id', 'source_column', 'source_cell_type') if row.get(k) is not None}


def entity_evidence(entity_id: str, engine=None) -> dict[str, Any]:
    """Return exact-ID evidence. Null units/dates stay null; no spatial inference."""
    if not isinstance(entity_id, str) or not entity_id.strip() or len(entity_id) > 512:
        raise ValueError('entity_id must be a nonempty canonical ID of at most 512 characters')
    owned = engine is None
    if owned:
        from .service import engine as create_engine
        engine = create_engine()
    try:
        return _entity_evidence(entity_id, _Reader(engine))
    finally:
        if owned:
            engine.dispose()


def _entity_evidence(entity_id, reader):
    result = _base()
    result.update(entity=None, related_entities=[], relations=[], records=[], sources=[], gaps=[],
                  coverage={'counts': {}, 'truncated': [], 'unavailable_sections': []})
    params = {'id': entity_id, 'limit': LIMIT + 1}
    entities = reader.rows('entity', 'SELECT entity_id,canonical_name,entity_type,region_id FROM dim_entity WHERE entity_id=:id LIMIT 1', params)
    if not entities:
        result['status'] = 'unavailable' if reader.unavailable else 'not_found'
        result['coverage']['unavailable_sections'] = reader.unavailable
        return result
    result['entity'] = entities[0]
    direct = reader.rows('relations', "SELECT relation_id,subject_entity_id,predicate,object_entity_id,metadata FROM bridge_energy_relation WHERE relation_status='ACTIVE' AND (subject_entity_id=:id OR object_entity_id=:id) ORDER BY relation_id LIMIT :limit", params)
    bridges = reader.rows('hydrology_links', 'SELECT link_id,hpp_entity_id,station_entity_id,river_entity_id,station_role,derivation_method,evidence FROM bridge_hpp_hydrology_station WHERE hpp_entity_id=:id OR station_entity_id=:id OR river_entity_id=:id ORDER BY link_id LIMIT :limit', params)
    dependencies = set()
    for bridge in bridges:
        evidence = _metadata(bridge['evidence'])
        deps = [evidence[k]['relation_id'] for k in ('hpp_river_relation', 'station_river_relation')
                if isinstance(evidence.get(k), dict) and evidence[k].get('relation_id')]
        dependencies.update(deps)
        result['relations'].append({'id': bridge['link_id'], 'subject_id': bridge['hpp_entity_id'],
            'object_id': bridge['station_entity_id'], 'via_entity_id': bridge['river_entity_id'],
            'predicate': bridge['station_role'], 'evidence_type': 'COMPUTED',
            'derivation_method': bridge['derivation_method'], 'provenance': evidence, 'depends_on': deps})
    if dependencies:
        extra = reader.rows('relation_dependencies', "SELECT relation_id,subject_entity_id,predicate,object_entity_id,metadata FROM bridge_energy_relation WHERE relation_status='ACTIVE' AND relation_id IN :ids ORDER BY relation_id LIMIT :limit", {'ids': sorted(dependencies), 'limit': LIMIT+1}, expanding=('ids',))
        direct = list({row['relation_id']: row for row in direct + extra}.values())
    for row in direct:
        result['relations'].append({'id': row['relation_id'], 'subject_id': row['subject_entity_id'],
            'object_id': row['object_entity_id'], 'predicate': row['predicate'], 'evidence_type': 'DIRECT',
            'verification_status': 'ASSERTED_NOT_INDEPENDENTLY_VERIFIED',
            'provenance': _metadata(row['metadata']), 'depends_on': []})
    unresolved = dependencies - {row['relation_id'] for row in direct}
    if unresolved:
        result['gaps'].append({'code': 'UNRESOLVED_RELATION_DEPENDENCIES', 'message': 'Some bridge assertions lack available active source relations.', 'ids': sorted(unresolved)})
    related_ids = {r[k] for r in result['relations'] for k in ('subject_id','object_id','via_entity_id') if r.get(k)} - {entity_id}
    if related_ids:
        result['related_entities'] = reader.rows('related_entities', 'SELECT entity_id,canonical_name,entity_type FROM dim_entity WHERE entity_id IN :ids ORDER BY entity_id LIMIT :limit', {'ids': sorted(related_ids), 'limit': LIMIT+1}, expanding=('ids',))
    sections = [
        ('annual_generation', 'fact_hydropower_generation_annual', 'year', 'generation_annual', 'generation_value', 'generation_unit'),
        ('quarterly_generation', 'fact_hydropower_generation_quarterly', 'year,quarter', 'generation_quarterly', 'generation_value', 'generation_unit'),
        ('tariff', 'fact_hydropower_tariff', 'source_row', 'tariff', 'tariff_value', 'tariff_unit'),
        ('workforce', 'fact_hydropower_workforce', 'source_row', 'workplaces_total', 'total_jobs', None),
    ]
    assets = set()
    for section, table, order, metric, value_key, unit_key in sections:
        rows = reader.rows(section, f'SELECT * FROM {table} WHERE station_entity_id=:id ORDER BY {order} LIMIT :limit', params)
        for row in rows:
            period = _period(row.get('year'), row.get('quarter'))
            limits = []
            unit = row.get(unit_key) if unit_key else 'reported_workplaces'
            unit_status = row.get('unit_status') or ('SOURCE_UNIT_PRESENT' if unit else 'UNSPECIFIED_IN_SOURCE')
            if unit is None:
                limits.append('UNIT_UNSPECIFIED')
            if period['resolution'] == 'unknown':
                limits.append('PERIOD_UNSPECIFIED')
            if section == 'workforce':
                limits.extend(['UNVERIFIED_EMPLOYEE_HEADCOUNT', 'NOT_JOBS_CREATED'])
            primary_key = ('year','quarter','source_name') if section == 'quarterly_generation' else ('year','source_name') if section == 'annual_generation' else ('source_name',)
            key = ':'.join(str(row.get(k) or '') for k in primary_key)
            result['records'].append({'evidence_id': f'{table}:{entity_id}:{key}', 'entity_id': entity_id,
                'metric': metric, 'value': row[value_key], 'unit': unit, 'unit_status': unit_status,
                'period': period, 'provenance': [_source(row)], 'limitations': limits,
                'raw_value': row.get('generation_value_raw', row.get('tariff_value_raw', row[value_key])),
                'source_column': row.get('source_column'), 'source_cell_type': row.get('source_cell_type'),
                'quality_flags': row.get('quality_flags') or [],
                'metadata': _metadata(row.get('metadata')),
                'components': {k: row[k] for k in ('female_jobs','male_jobs','total_jobs_derivation') if k in row}})
            if row.get('source_asset_id'):
                assets.add(row['source_asset_id'])
    capacities = reader.rows('capacity', 'SELECT capacity_mw,metadata FROM dim_energy_facility WHERE entity_id=:id LIMIT 1', params)
    for capacity in capacities:
        if capacity['capacity_mw'] is None:
            continue
        metadata = _metadata(capacity['metadata'])
        result['records'].append({'evidence_id': f'dim_energy_facility:{entity_id}:capacity_mw',
            'entity_id':entity_id, 'metric':'capacity', 'value':capacity['capacity_mw'],
            'unit':'MW', 'unit_status':'CANONICAL_SCHEMA_UNIT', 'period':_period(),
            'provenance':[_source(metadata)], 'limitations':['PERIOD_UNSPECIFIED'],
            'metadata':{'source_column': 'Суммарная установленная мощность (МВт)' if metadata.get('source_name')=='kz-renewable-registry-hydro' else 'capacity_mw'}})
    normalized = reader.rows('quarterly_reference_scale', 'SELECT year,quarter,source_name,generation_normalization_factor,generation_value_normalized,generation_normalization_status,generation_normalization_confidence,generation_reference_unit FROM vw_hydropower_generation_normalized WHERE station_entity_id=:id ORDER BY year,quarter LIMIT :limit', params)
    for row in normalized:
        evidence_id = f"fact_hydropower_generation_quarterly:{entity_id}:{row['year']}:{row['quarter']}:{row['source_name']}"
        record = next((r for r in result['records'] if r['evidence_id']==evidence_id), None)
        if record:
            record['reference_scale_normalization'] = {
                'factor':row['generation_normalization_factor'], 'value':row['generation_value_normalized'],
                'status':row['generation_normalization_status'], 'confidence':row['generation_normalization_confidence'],
                'reference_unit':row['generation_reference_unit'],
                'interpretation':'NOT_PHYSICAL_UNIT_CONVERSION',
                'method':'quarter_matched_station_log10_scale_shift'}
    observations = reader.rows('observations', 'SELECT o.canonical_fact_id,o.parameter_id,p.parameter_name,o.value_numeric,o.unit,o.observation_date,o.canonical_metadata FROM fact_observation o LEFT JOIN dim_parameter p ON p.parameter_id=o.parameter_id WHERE o.entity_id=:id ORDER BY o.observation_date DESC,o.canonical_fact_id LIMIT :limit', params)
    provenance = []
    if observations:
        provenance = reader.rows('observation_provenance', 'SELECT canonical_fact_id,asset_id,source_id,evidence_id,metadata FROM fact_provenance WHERE canonical_fact_id IN :ids ORDER BY canonical_fact_id,asset_id LIMIT :limit', {'ids':[o['canonical_fact_id'] for o in observations], 'limit': LIMIT+1}, expanding=('ids',))
    for row in observations:
        refs = [p for p in provenance if p['canonical_fact_id']==row['canonical_fact_id']]
        assets.update(p['asset_id'] for p in refs if p.get('asset_id'))
        metadata = _metadata(row.get('canonical_metadata'))
        result['records'].append({'evidence_id': row['canonical_fact_id'], 'entity_id': entity_id,
            'metric': row['parameter_name'] or row['parameter_id'], 'value': row['value_numeric'],
            'unit': row['unit'], 'unit_status': metadata.get('unit_status') or ('SOURCE_UNIT_PRESENT' if row['unit'] else 'UNSPECIFIED_IN_SOURCE'),
            'period': _period(observed=row['observation_date']), 'provenance': refs, 'metadata': metadata,
            'limitations': ([] if refs else ['SOURCE_REFERENCE_UNAVAILABLE']) + ([] if row['observation_date'] else ['PERIOD_UNSPECIFIED']) + ([] if row['unit'] else ['UNIT_UNSPECIFIED'])})
    if assets:
        result['sources'] = reader.rows('sources', 'SELECT asset_id,source_id,original_filename,source_url,publication_date,sha256 FROM dim_document WHERE asset_id IN :ids ORDER BY asset_id LIMIT :limit', {'ids': sorted(assets), 'limit': LIMIT+1}, expanding=('ids',))
        for asset in sorted(assets - {source['asset_id'] for source in result['sources']}):
            fallback = _asset_metadata(asset)
            if fallback:
                result['sources'].append(fallback)
    missing_assets = assets - {source['asset_id'] for source in result['sources']}
    if missing_assets:
        result['gaps'].append({'code': 'UNRESOLVED_SOURCE_ASSETS',
            'message': 'Source asset references are preserved, but document metadata is unavailable.',
            'ids': sorted(missing_assets)})
    present = {r['metric'] for r in result['records']}
    for metric in ('generation_annual','generation_quarterly','workplaces_total','tariff'):
        if metric not in present:
            result['gaps'].append({'code': f'NO_{metric.upper()}_RECORDS', 'message': f'No available {metric} evidence for this exact entity ID.'})
    for code in sorted({code for r in result['records'] for code in r['limitations']}):
        result['gaps'].append({'code':code, 'message':code.replace('_',' ').capitalize()})
    result['gaps'].append({'code':'CAUSAL_BASELINE_UNAVAILABLE', 'message':'These records do not establish causal social, economic or hydrological impacts.'})
    for code in ('MISSING_NET_HEAD','MISSING_TURBINE_FLOW','MISSING_EFFICIENCY'):
        result['gaps'].append({'code':code,'message':f'{code.replace("_", " ").capitalize()}; source observations are not substituted for scenario inputs.'})
    for record in result['records']:
        if record['metric'] in ('generation_annual','generation_quarterly','capacity'):
            from .energy_units import normalize_energy_quantity
            record['normalized_quantity'] = normalize_energy_quantity(
                record['value'], record['unit'], 'power' if record['metric']=='capacity' else 'energy')
        record['calculation_gate'] = {
            'unit_qualified': record['unit'] is not None and record['unit_status'] not in ('UNSPECIFIED_IN_SOURCE','UNSPECIFIED_BY_SOURCE'),
            'period_qualified': record['period']['resolution'] != 'unknown',
            'causal_inference_allowed': False,
        }
    result['coverage'] = {'counts': {k:len(result[k]) for k in ('records','relations','related_entities','sources')},
                          'truncated': reader.truncated, 'unavailable_sections': reader.unavailable,
                          'limit_per_section': LIMIT, 'scope': 'exact canonical entity; related observations are not substituted'}
    if reader.unavailable or reader.truncated or unresolved or missing_assets:
        result['status'] = 'partial'
    return result


def assessment_inventory(engine=None) -> dict[str, Any]:
    owned = engine is None
    if owned:
        from .service import engine as create_engine
        engine = create_engine()
    try:
        reader = _Reader(engine)
        result = _base()
        result['entities'] = reader.rows('entities', "SELECT entity_id,canonical_name,entity_type FROM dim_entity WHERE entity_type='hydropower_plant' ORDER BY canonical_name,entity_id LIMIT :limit", {'limit':LIMIT+1})
        queries = {
            'hydropower_plants': "SELECT count(*) AS n FROM dim_entity WHERE entity_type='hydropower_plant'",
            'annual_generation_records': 'SELECT count(*) AS n FROM fact_hydropower_generation_annual',
            'quarterly_generation_records': 'SELECT count(*) AS n FROM fact_hydropower_generation_quarterly',
            'workforce_records': 'SELECT count(*) AS n FROM fact_hydropower_workforce',
            'tariff_records': 'SELECT count(*) AS n FROM fact_hydropower_tariff',
            'hydrology_links': 'SELECT count(*) AS n FROM bridge_hpp_hydrology_station',
            'observations': 'SELECT count(*) AS n FROM fact_observation',
        }
        result['counts'] = {}
        for key, query in queries.items():
            rows = reader.rows(key, query)
            result['counts'][key] = rows[0]['n'] if rows else None
        result['coverage'] = {'truncated': reader.truncated, 'unavailable_sections': reader.unavailable, 'entity_list_limit':LIMIT}
        result['limitations'] = ['Quarterly values with unspecified units cannot be treated as measured MWh.',
            'Undated source workplaces are not verified employees or jobs caused by a project.',
            'Same-river links do not identify turbine flow, upstream/downstream roles or exposed populations.',
            'Tariffs lacking units and effective dates cannot support gross energy value calculations.',
            'Source coverage is descriptive; no causal impact baseline is supplied.']
        result['status'] = 'partial' if reader.unavailable else 'ok'
        if reader.unavailable and not result['entities'] and all(v is None for v in result['counts'].values()):
            result['status'] = 'unavailable'
        return result
    finally:
        if owned:
            engine.dispose()
