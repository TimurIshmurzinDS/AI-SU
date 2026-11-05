"""Bounded, read-only canonical evidence dossiers; associations never imply impact."""
from __future__ import annotations

import calendar
import copy
import hashlib
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from functools import lru_cache
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.exc import SQLAlchemyError
from .hpp_water_links import append_hpp_water_links

LIMIT = 200
SCHEMA_VERSION = '1.0'
EVIDENCE_ROOT = Path(__file__).resolve().parents[2] / 'AI-For-Energy-parser/storage/evidence'
INTERPRETATION_PATH = Path(__file__).resolve().parents[2] / 'data/assessment_context/quarterly-unit-evidence.json'


@lru_cache(maxsize=4)
def _read_interpretation(path, mtime_ns, size):
    if size > 2_000_000:
        raise ValueError('Interpretation registry exceeds bounded publication size')
    payload = json.loads(Path(path).read_text(encoding='utf-8'))
    if payload.get('schema_version') != 'quarterly-unit-interpretation-v1':
        raise ValueError('Unsupported interpretation registry')
    return {
        'quarterly': {r['evidence_id']:r for r in payload.get('quarterly_records', [])},
        'annual': {r['evidence_id']:r for r in payload.get('annual_attribution_conflicts', [])},
        'aliases':payload.get('source_record_crosswalk', []),
        'generated_at':payload.get('generated_at'), 'status':'ok',
    }


def _interpretation_registry():
    try:
        stat = INTERPRETATION_PATH.stat()
        return _read_interpretation(str(INTERPRETATION_PATH.resolve()), stat.st_mtime_ns, stat.st_size)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {'quarterly':{}, 'annual':{}, 'aliases':[], 'status':'unavailable'}


def _apply_record_interpretation(record, registry):
    index = registry['annual'] if record['metric']=='generation_annual' else registry['quarterly']
    evidence = index.get(record['evidence_id'])
    if evidence is None:
        return
    references = record.get('provenance') or [{}]
    source = references[0]
    consistent = record['value'] == evidence.get('expected_value') and all(
        source.get(k) == evidence[k] for k in ('source_row','source_sheet','source_asset_id') if k in evidence)
    field = 'attribution_review' if record['metric']=='generation_annual' else 'unit_reconciliation'
    if not consistent:
        record[field] = {'status':'INTERPRETATION_SNAPSHOT_MISMATCH',
                         'message':'Current value/source differs from the reviewed publication; derived interpretation withheld.'}
        record['limitations'].append('INTERPRETATION_SNAPSHOT_MISMATCH')
        return
    record[field] = copy.deepcopy(evidence)
    if record['metric']=='generation_annual':
        record['limitations'].append(evidence['status'])
        record[field]['original_attribution_retained'] = True
    elif evidence.get('status') in ('ANNUAL_STATION_IDENTITY_CONFLICT','ANNUAL_SINGLE_PLANT_VS_REGISTRY_AGGREGATE'):
        record['limitations'].append(evidence['status'])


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
        self.optional_unavailable = []

    def rows(self, section, sql, params=None, *, expanding=(), bounded=True, optional=False):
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
            (self.optional_unavailable if optional else self.unavailable).append(section)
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
    interpretation = _interpretation_registry()
    result.update(entity=None, related_entities=[], relations=[], records=[], sources=[], gaps=[],
                  superseded_records=[],attribution_corrections=[],
                  coverage={'counts': {}, 'truncated': [], 'unavailable_sections': []})
    params = {'id': entity_id, 'limit': LIMIT + 1}
    entities = reader.rows('entity', 'SELECT entity_id,canonical_name,entity_type,region_id FROM dim_entity WHERE entity_id=:id LIMIT 1', params)
    if not entities:
        result['status'] = 'unavailable' if reader.unavailable else 'not_found'
        result['coverage']['unavailable_sections'] = reader.unavailable
        return result
    result['entity'] = entities[0]
    for alias in interpretation['aliases']:
        proof = alias.get('evidence') or {}
        if (entity_id not in (alias.get('alias_entity_id'),alias.get('canonical_entity_id'))
                or alias.get('classification') != 'CONFIRMED_SAME_SOURCE_RECORD'
                or alias.get('equivalence_type') != 'SAME_SOURCE_REGISTRY_RECORD'
                or proof.get('capacity_consistent') is not True
                or proof.get('bin_verified_against_original') is not True):
            continue
        subject, target = alias['alias_entity_id'], alias['canonical_entity_id']
        result['relations'].append({
            'id':'source-record-equivalence-'+hashlib.sha256(f'{subject}|{target}'.encode()).hexdigest()[:20],
            'subject_id':subject,'object_id':target,'predicate':'SAME_SOURCE_REGISTRY_RECORD',
            'evidence_type':'SOURCE_RECORD_EQUIVALENCE','verification_status':'ORIGINAL_ROW_BIN_CAPACITY_VERIFIED',
            'physical_entity_equivalence_asserted':False,'depends_on':[],
            'provenance':{k:v for k,v in proof.items() if k!='original_workbook_path'},
        })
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
    append_hpp_water_links(reader,result,entity_id)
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
    reviewed=reader.rows('reviewed_attribution', '''SELECT * FROM vw_reviewed_hydropower_generation_annual
        WHERE correction_id IS NOT NULL AND (station_entity_id=:id OR original_entity_id=:id)
        ORDER BY year,correction_id LIMIT :limit''',params,optional=True)
    correction_source_ids=set()
    for row in reviewed:
        proof=_metadata(row['attribution_evidence'])
        original_id=f"fact_hydropower_generation_annual:{row['original_entity_id']}:{row['year']}:{row['source_name']}"
        review={'status':'REVIEWED_ATTRIBUTION_CORRECTION','correction_id':row['correction_id'],
                'original_entity_id':row['original_entity_id'],'corrected_entity_id':row['station_entity_id'],
                'original_evidence_id':original_id,'original_attribution_retained':True,'evidence':proof}
        result['attribution_corrections'].append(review)
        correction_source_ids.update(p['source_id'] for p in proof.get('source_proof',[]) if p.get('source_id'))
        if row['original_entity_id']==entity_id:
            original=next((r for r in result['records'] if r['evidence_id']==original_id),None)
            if original:
                result['records'].remove(original)
                original['attribution_review']=review
                original['limitations'].append('ATTRIBUTION_SUPERSEDED_BY_REVIEW')
                original['calculation_gate']={'interpretation_eligible':False,'causal_inference_allowed':False}
                result['superseded_records'].append(original)
        if row['station_entity_id']==entity_id:
            result['records'].append({'evidence_id':'reviewed-generation:'+row['correction_id'],
                'entity_id':entity_id,'metric':'generation_annual','value':row['generation_value'],
                'unit':row['generation_unit'],'unit_status':'SOURCE_UNIT_PRESENT',
                'period':_period(row['year']),'provenance':[_source(row)],
                'raw_value':row['generation_value'],'limitations':[],
                'metadata':_metadata(row['metadata']),'attribution_review':review})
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
    pilot = reader.rows('pilot_records', '''SELECT evidence_id,source_id,entity_id,metric,value_numeric,value_text,
        unit,period_start,period_end,reporting_year,temporal_basis,source_locator,metadata_json
        FROM fact_pilot_evidence WHERE entity_id=:id ORDER BY evidence_id LIMIT :limit''', params, optional=True)
    pilot_ids = {row['source_id'] for row in pilot} | correction_source_ids
    for row in pilot:
        metadata = _metadata(row['metadata_json'])
        basis = row['temporal_basis']
        period = {'start':row['period_start'],'end':row['period_end'],
                  'resolution':'reported_interval' if row['period_start'] and row['period_end'] else 'unknown'}
        limitations = list(metadata.get('limitations') or [])
        if basis=='DESIGN_PARAMETER':
            limitations.append('DESIGN_NOT_OPERATIONAL_OBSERVATION')
        if not period['start']:
            limitations.append('PERIOD_UNSPECIFIED')
        if row['metric']=='reported_employee_count':
            limitations.append('EMPLOYEES_NOT_JOBS_CREATED')
        result['records'].append({
            'evidence_id':row['evidence_id'],'entity_id':entity_id,'metric':row['metric'],
            'value':row['value_numeric'] if row['value_numeric'] is not None else row['value_text'],
            'unit':row['unit'],'unit_status':'SOURCE_UNIT_PRESENT' if row['unit'] else 'UNSPECIFIED_IN_SOURCE',
            'period':period,'reporting_year':row['reporting_year'],'temporal_basis':basis,
            'provenance':[{'asset_id':row['source_id'],'source_id':row['source_id'],'source_locator':row['source_locator']}],
            'raw_value':metadata.get('source_value',row['value_numeric']),
            'raw_unit':metadata.get('source_unit',row['unit']),
            'limitations':limitations,'metadata':metadata,
        })
    if assets:
        result['sources'] = reader.rows('sources', 'SELECT asset_id,source_id,original_filename,source_url,publication_date,sha256 FROM dim_document WHERE asset_id IN :ids ORDER BY asset_id LIMIT :limit', {'ids': sorted(assets), 'limit': LIMIT+1}, expanding=('ids',))
        for asset in sorted(assets - {source['asset_id'] for source in result['sources']}):
            fallback = _asset_metadata(asset)
            if fallback:
                result['sources'].append(fallback)
    if pilot_ids:
        pilot_sources = reader.rows('pilot_sources', '''SELECT source_id,url,retrieved_at,sha256,publisher,document_title
            FROM pilot_evidence_source WHERE source_id IN :ids ORDER BY source_id LIMIT :limit''',
            {'ids':sorted(pilot_ids),'limit':LIMIT+1},expanding=('ids',),optional=True)
        for source in pilot_sources:
            result['sources'].append({'asset_id':source['source_id'],'source_id':source['source_id'],
                'source_url':source['url'],'retrieved_at':source['retrieved_at'],'sha256':source['sha256'],
                'publisher':source['publisher'],'original_filename':source['document_title'],
                'metadata_origin':'pilot_evidence_source'})
        unresolved_pilot = pilot_ids - {source['source_id'] for source in pilot_sources}
        assets.update(unresolved_pilot)
    from .basin_water_evidence import append_basin_water_evidence
    append_basin_water_evidence(reader, result, entity_id)
    _append_satellite_evidence(reader, result, entity_id)
    from .basin_satellite_evidence import append_basin_satellite_evidence
    append_basin_satellite_evidence(reader,result,entity_id)
    from .basin_jrc import append_basin_jrc_evidence
    append_basin_jrc_evidence(reader,result,entity_id)
    from .hpp_identity_review import append_hpp_identity_review
    append_hpp_identity_review(result,entity_id)
    missing_assets = assets - {source['asset_id'] for source in result['sources']}
    if missing_assets:
        result['gaps'].append({'code': 'UNRESOLVED_SOURCE_ASSETS',
            'message': 'Source asset references are preserved, but document metadata is unavailable.',
            'ids': sorted(missing_assets)})
    for record in result['records']:
        if record['metric'] in ('generation_annual','generation_quarterly'):
            _apply_record_interpretation(record, interpretation)
        if (record['metric']=='generation_quarterly' and result['attribution_corrections']
                and (record.get('unit_reconciliation') or {}).get('status')=='ANNUAL_STATION_IDENTITY_CONFLICT'):
            record['unit_reconciliation']['historical_status']='ANNUAL_STATION_IDENTITY_CONFLICT'
            record['unit_reconciliation']['status']='ATTRIBUTION_REVIEWED_UNITS_STILL_UNRESOLVED'
            record['unit_reconciliation']['correction_ids']=[r['correction_id'] for r in result['attribution_corrections']]
            record['limitations']=[code for code in record['limitations'] if code!='ANNUAL_STATION_IDENTITY_CONFLICT']
    if interpretation['status'] != 'ok':
        result['gaps'].append({'code':'INTERPRETATION_REGISTRY_UNAVAILABLE',
            'message':'Curated unit reconciliation and attribution review are unavailable.'})
    present = {r['metric'] for r in result['records']}
    if any(r['metric']=='generation_annual_mwh' and r.get('temporal_basis')=='OBSERVED_REPORT' for r in result['records']):
        present.add('generation_annual')
    for metric in ('generation_annual','generation_quarterly','workplaces_total','tariff'):
        if metric not in present:
            result['gaps'].append({'code': f'NO_{metric.upper()}_RECORDS', 'message': f'No available {metric} evidence for this exact entity ID.'})
    for code in sorted({code for r in result['records'] for code in r['limitations']}):
        result['gaps'].append({'code':code, 'message':code.replace('_',' ').capitalize()})
    result['gaps'].append({'code':'CAUSAL_BASELINE_UNAVAILABLE', 'message':'These records do not establish causal social, economic or hydrological impacts.'})
    for code in ('MISSING_NET_HEAD','MISSING_TURBINE_FLOW','MISSING_EFFICIENCY'):
        result['gaps'].append({'code':code,'message':f'{code.replace("_", " ").capitalize()}; source observations are not substituted for scenario inputs.'})
    for record in result['records']:
        is_pilot_power = record['metric'].startswith('installed_capacity')
        is_pilot_energy = record['metric'] in ('design_mean_annual_energy_mwh','generation_annual_mwh')
        if record['metric'] in ('generation_annual','generation_quarterly','capacity') or is_pilot_power or is_pilot_energy:
            from .energy_units import normalize_energy_quantity
            record['normalized_quantity'] = normalize_energy_quantity(
                record['value'], record['unit'], 'power' if record['metric']=='capacity' or is_pilot_power else 'energy')
        record['calculation_gate'] = {
            'unit_qualified': record['unit'] is not None and record['unit_status'] not in ('UNSPECIFIED_IN_SOURCE','UNSPECIFIED_BY_SOURCE'),
            'period_qualified': record['period']['resolution'] != 'unknown',
            'interpretation_eligible': interpretation['status']=='ok' and not any(code in record['limitations'] for code in (
                'COMPUTED_UNVALIDATED','ENTITY_ATTRIBUTION_CONFLICT','ENTITY_SCOPE_CONFLICT','INTERPRETATION_SNAPSHOT_MISMATCH',
                'ANNUAL_STATION_IDENTITY_CONFLICT','ANNUAL_SINGLE_PLANT_VS_REGISTRY_AGGREGATE')),
            'causal_inference_allowed': False,
        }
    result['coverage'] = {'counts': {k:len(result[k]) for k in ('records','relations','related_entities','sources')},
                          'truncated': reader.truncated, 'unavailable_sections': reader.unavailable,
                          'optional_unavailable_sections':reader.optional_unavailable,
                          'limit_per_section': LIMIT, 'scope': 'exact canonical entity; related observations are not substituted'}
    result['coverage']['interpretation_registry_status'] = interpretation['status']
    result['coverage']['interpretation_registry_generated_at'] = interpretation.get('generated_at')
    if (reader.unavailable or reader.truncated or unresolved or missing_assets or interpretation['status']!='ok'
            or any(not r['calculation_gate']['interpretation_eligible'] for r in result['records'])):
        result['status'] = 'partial'
    return result


def _append_satellite_evidence(reader, result, entity_id):
    """Exact entity membership; bounded used-scene lineage, no server paths."""
    months = reader.rows('satellite_months', '''SELECT * FROM pilot_satellite_month
        WHERE canonical_entity_id=:id ORDER BY month DESC,job_id LIMIT :limit''',
        {'id':entity_id,'limit':LIMIT+1},optional=True)
    if not months:
        return
    scenes = reader.rows('satellite_used_scenes', '''SELECT b.job_id,b.month,s.scene_id,
        s.source_url,s.provider,s.acquisition_datetime FROM bridge_pilot_satellite_scene b
        JOIN pilot_satellite_scene s ON s.scene_id=b.scene_id
        JOIN pilot_satellite_month m ON m.job_id=b.job_id AND m.month=b.month
        WHERE m.canonical_entity_id=:id AND b.used_in_composite=TRUE
        ORDER BY b.month DESC,b.job_id,s.scene_id LIMIT :limit''',
        {'id':entity_id,'limit':LIMIT+1},optional=True)
    known_sources={s['asset_id'] for s in result['sources']}
    for row in months:
        meta=_metadata(row['metadata_json'])
        month=meta.get('published_month') or {}
        identifier=f"satellite-month:{row['job_id']}:{row['month']}"
        used=[s for s in scenes if (s['job_id'],s['month'])==(row['job_id'],row['month'])]
        proofs={s['scene_id']:s for s in month.get('sources',[]) if s.get('selected_pixels',0)>0}
        limitations=['COMPUTED_UNVALIDATED','REQUESTED_AOI_NOT_ENTIRE_WATER_BODY',
                      'WATER_AREA_NOT_FLOW_OR_POWER'] + list(month.get('quality_flags') or [])
        metadata={key:row[key] for key in ('job_id','month','component_id','object_scope','quality_state','scientific_validation')}
        metadata.update({key:month.get(key) for key in ('aoi_area_km2','water_area_lower_km2',
            'water_area_upper_km2','valid_pixel_fraction','unknown_area_km2','target_association',
            'method_version','scope','observed_acquisition_days')})
        metadata.update({key:meta.get(key) for key in ('result_sha256','plan_sha256','publication_sha256',
            'catalogue_sha256','temporal_semantics','spatial_semantics')})
        refs=[]
        for scene in used:
            source_id='satellite-scene:'+scene['scene_id']
            proof=proofs.get(scene['scene_id'],{})
            refs.append({'asset_id':source_id,'scene_id':scene['scene_id'],
                         'metadata_sha256':proof.get('metadata_sha256')})
            if source_id not in known_sources:
                result['sources'].append({'asset_id':source_id,'source_id':scene['scene_id'],
                    'source_url':scene['source_url'],'publisher':scene['provider'],
                    'publication_date':scene['acquisition_datetime'],
                    'sha256':proof.get('metadata_sha256'),'hash_scope':'archived_scene_metadata'})
                known_sources.add(source_id)
            result['relations'].append({'id':identifier+':derived:'+scene['scene_id'],
                'subject_id':identifier,'object_id':source_id,'predicate':'DERIVED_FROM',
                'kind':'COMPUTED','verification_status':'ARCHIVED_SELECTED_PIXEL_ASSOCIATION',
                'selected_pixels':proof.get('selected_pixels'),'depends_on':[]})
        if not refs:
            limitations.append('SOURCE_REFERENCE_UNAVAILABLE')
        result['records'].append({'evidence_id':identifier,'entity_id':entity_id,
            'metric':'satellite_water_area','value':month.get('water_area_km2'),'unit':'km2',
            'unit_status':'COMPUTED_UNIT_PRESENT','temporal_basis':'MONTHLY_PIXEL_COMPOSITE',
            'period':{'start':row['period_start'],'end':row['period_end'],'resolution':'month'},
            'metadata':metadata,'provenance':refs,'limitations':limitations})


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
        pilot_count = reader.rows('pilot_evidence_records','SELECT count(*) AS n FROM fact_pilot_evidence',optional=True)
        result['counts']['pilot_evidence_records'] = pilot_count[0]['n'] if pilot_count else None
        result['coverage'] = {'truncated': reader.truncated, 'unavailable_sections': reader.unavailable,
            'optional_unavailable_sections':reader.optional_unavailable, 'entity_list_limit':LIMIT}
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
