"""Evidence coverage of the reviewed drainage basin, never an administrative proxy."""
from __future__ import annotations
from collections import Counter
from functools import lru_cache
import json
import math
import hashlib
from pathlib import Path

from .assessment_evidence import _Reader,_base,LIMIT

DATA=Path(__file__).resolve().parents[2]/'data/assessment_context'


@lru_cache(maxsize=6)
def _load(path,mtime,size):
    if size>20_000_000:
        raise ValueError('Basin publication exceeds bounded size')
    return json.loads(Path(path).read_text(encoding='utf-8'))


def publication(name):
    path=DATA/name
    try:
        stat=path.stat()
        return _load(str(path),stat.st_mtime_ns,stat.st_size)
    except (OSError,ValueError):
        return {}


def _climate_status(payload,boundary_sha):
    if payload.get('schema_version')!='ili-balkhash-precipitation/v1':
        return 'unavailable'
    if not boundary_sha or payload.get('geometry_sha256')!=boundary_sha:
        return 'geometry_mismatch'
    months=[s.get('month') for s in payload.get('sources',[])]
    zones=[z.get('zone_id') for z in payload.get('zones',[])]
    records=payload.get('observations',[])
    pairs=[(r.get('zone_id'),r.get('month')) for r in records]
    if (not months or not all(months) or len(set(months))!=len(months)
            or 'ili-balkhash-full-basin' not in zones or len(set(zones))!=len(zones)
            or len(set(pairs))!=len(pairs) or set(pairs)!={(z,m) for z in zones for m in months}):
        return 'incomplete_publication'
    for row in records:
        fraction=row.get('valid_area_fraction')
        value=row.get('precipitation_mm')
        if (not isinstance(fraction,(int,float)) or not math.isfinite(fraction) or not 0<=fraction<=1
                or (value is not None and (not isinstance(value,(int,float)) or not math.isfinite(value) or value<0))
                or (fraction==0 and value is not None) or (fraction>0 and value is None)):
            return 'invalid_values'
    return 'available'


def basin_boundary():
    scope=publication('ili-balkhash-full-scope.json')
    path=DATA/'ili_balkhash_connected_basin.geojson'
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=(scope.get('boundary') or {}).get('sha256'):
        raise RuntimeError('Reviewed basin geometry checksum mismatch')
    return json.loads(raw)


def basin_coverage(engine=None,*,scope=None,precipitation=None):
    scope=publication('ili-balkhash-full-scope.json') if scope is None else scope
    precipitation=publication('ili_balkhash_precipitation.json') if precipitation is None else precipitation
    result=_base()
    result.update(scope_name=scope.get('scope_name'),scope_review_status=scope.get('status'),
        boundary={k:v for k,v in (scope.get('boundary') or {}).items() if k not in {'path','local_path'}},
        canonical_entity_counts={},observations=[],gaps=[],observational_coverage_complete=False,
        reference_inventory=scope.get('reference_counts',{}),exclusions=scope.get('exclusions',[]))
    members=scope.get('canonical_members') or []
    result['boundary']['geojson_url']='/api/analytics/assessment/basin-boundary'
    ids=sorted({m['entity_id'] for m in members if isinstance(m,dict) and isinstance(m.get('entity_id'),str)})
    if not ids:
        result.update(status='unavailable',gaps=[{'code':'REVIEWED_BASIN_SCOPE_UNAVAILABLE',
            'message':'No reviewed canonical membership; administrative proximity is not substituted.'}])
        return result
    owned=engine is None
    if owned:
        from .service import engine as create_engine
        engine=create_engine()
    try:
        reader=_Reader(engine)
        params={'ids':ids,'limit':LIMIT+1}
        entities=reader.rows('basin_entities','''SELECT entity_id,canonical_name,entity_type FROM dim_entity
            WHERE entity_id IN :ids ORDER BY entity_type,canonical_name''',params,expanding=('ids',),bounded=False)
        result['canonical_entity_counts']=dict(Counter(row['entity_type'] for row in entities))
        result['reference_point_entity_counts']=dict(Counter(m.get('entity_type') for m in members if m.get('reference_layer_only')))
        result['canonical_members']=entities
        result['membership_proof']=members
        result['observations']=reader.rows('basin_observations','''SELECT parameter_id,unit,count(*) AS records,
            count(DISTINCT entity_id) AS entities,min(observation_date) AS first_date,max(observation_date) AS last_date
            FROM fact_observation WHERE entity_id IN :ids GROUP BY parameter_id,unit ORDER BY parameter_id,unit LIMIT :limit''',
            params,expanding=('ids',))
        missing=reader.rows('members_without_observations','''SELECT e.entity_id,e.canonical_name,e.entity_type
            FROM dim_entity e WHERE e.entity_id IN :ids AND NOT EXISTS
            (SELECT 1 FROM fact_observation o WHERE o.entity_id=e.entity_id)
            ORDER BY e.entity_type,e.canonical_name LIMIT :limit''',params,expanding=('ids',))
        result['members_without_legacy_observations']=missing
        missing_count=reader.rows('unobserved_member_count','''SELECT count(*) AS n FROM dim_entity e
            WHERE e.entity_id IN :ids AND NOT EXISTS (SELECT 1 FROM fact_observation o WHERE o.entity_id=e.entity_id)''',
            params,expanding=('ids',))
        result['members_without_legacy_observations_count']=missing_count[0]['n'] if missing_count else None
        result['hpp_evidence']=reader.rows('hpp_evidence','''SELECT metric,unit,temporal_basis,count(*) AS records,
            count(DISTINCT entity_id) AS entities,min(period_start) AS first_date,max(period_end) AS last_date
            FROM fact_pilot_evidence WHERE entity_id IN :ids GROUP BY metric,unit,temporal_basis
            ORDER BY metric,unit,temporal_basis LIMIT :limit''',params,expanding=('ids',),optional=True)
        result['water_resource_evidence']=reader.rows('water_resource_evidence','''SELECT metric,unit,evidence_basis,
            spatial_scope,count(*) AS records,count(DISTINCT entity_id) AS entities,
            min(period_start) AS first_date,max(period_end) AS last_date
            FROM fact_basin_water_resource WHERE entity_id IN :ids GROUP BY metric,unit,evidence_basis,spatial_scope
            ORDER BY metric,unit,evidence_basis,spatial_scope LIMIT :limit''',params,expanding=('ids',),optional=True)
        result['water_resource_sources']=reader.rows('water_resource_sources','''SELECT DISTINCT s.source_id,s.url,
            s.sha256,s.retrieved_at,s.publisher,s.document_title FROM basin_water_source s
            JOIN fact_basin_water_resource f ON f.source_id=s.source_id WHERE f.entity_id IN :ids
            ORDER BY s.source_id LIMIT :limit''',params,expanding=('ids',),optional=True)
        climate_state=_climate_status(precipitation,(scope.get('boundary') or {}).get('sha256'))
        result['satellite_reference_evidence']=reader.rows('basin_satellite_reference_evidence','''SELECT
            reference_feature_id,canonical_entity_id,count(*) AS records,min(month) AS first_month,max(month) AS last_month
            FROM reviewed_basin_satellite_month WHERE scope_id=:scope
            GROUP BY reference_feature_id,canonical_entity_id ORDER BY reference_feature_id LIMIT :limit''',
            {'scope':'ili-balkhash-connected-v1','limit':LIMIT+1},optional=True)
        climate_valid=climate_state=='available'
        result['precipitation']={'status':climate_state,
            'dataset':precipitation.get('dataset'),'dataset_url':precipitation.get('dataset_url'),
            'geometry_sha256':precipitation.get('geometry_sha256'),
            'aggregation':precipitation.get('aggregation'),'zone_count':len(precipitation.get('zones',[])),
            'months':sorted({s.get('month') for s in precipitation.get('sources',[]) if s.get('month')}),
            'sources':precipitation.get('sources',[]),
            'basin_monthly':[r for r in precipitation.get('observations',[]) if r.get('zone_id')=='ili-balkhash-full-basin'] if climate_valid else [],
            'limitations':precipitation.get('limitations',[])}
        if not climate_valid:
            result['gaps'].append({'code':'BASIN_PRECIPITATION_'+climate_state.upper()})
        result['gaps'].extend([
            {'code':'REFERENCE_FEATURES_ARE_NOT_MONITORING_STATIONS'},
            {'code':'MEASURED_TURBINE_FLOW_AND_NET_HEAD_NOT_BASINWIDE'},
            {'code':'CHINA_OPERATIONAL_SERIES_COVERAGE_NOT_ESTABLISHED'},
            {'code':'CAUSAL_IMPACT_BASELINE_UNAVAILABLE'}])
        reviews=(scope.get('identity_review') or {}).get('conflicts',[])
        result['hpp_identity_review']=[{k:r.get(k) for k in ('original_entity_id','new_project_entity_id','status')}
            for r in reviews]
        if reviews:result['gaps'].append({'code':'HPP_PROJECT_IDENTITY_REVIEW_APPLIED',
            'message':'Conflicting coordinates were withheld from the original plant; a separately documented planned project is distinguished.'})
        historical=publication('ili_balkhash_jrc_manifest.json')
        if historical.get('boundary_sha256')==(scope.get('boundary') or {}).get('sha256'):
            result['jrc_history']={k:historical.get(k) for k in ('schema_version','status','requested_months',
                'completed_months','missing_months','dataset','dataset_url','method','boundary_weighting',
                'grid_coverage','limitations')}
            result['jrc_history']['basin_monthly']=reader.rows('jrc_basin_monthly','''SELECT month,
                grid_area_km2,observed_area_km2,no_observation_area_km2,observed_water_area_km2,
                observed_area_fraction FROM reviewed_basin_jrc_month
                WHERE scope_id=:scope AND zone_id='ili-balkhash-full-basin'
                ORDER BY month,dataset_version LIMIT :limit''',{'scope':'ili-balkhash-connected-v1','limit':LIMIT+1},optional=True)
        population=publication('ili_balkhash_population_manifest.json')
        if population.get('boundary_sha256')==(scope.get('boundary') or {}).get('sha256'):
            result['population_context']={k:population.get(k) for k in ('dataset','years','method','unit',
                'exposure_inferred','causal_inference_allowed','limitations')}
            from .basin_population import basin_population
            baselines=[basin_population(year=y) for y in (2010,2020)]
            result['population_context']['basin_years']=[r['record'] for r in baselines if r['status']=='ok']
            result['population_context']['status']='ok' if all(r['status']=='ok' for r in baselines) else 'unavailable'
        unresolved=set(ids)-{row['entity_id'] for row in entities}
        if unresolved:
            result['gaps'].append({'code':'REVIEWED_MEMBER_MISSING_FROM_DWH','entity_ids':sorted(unresolved)})
        result['coverage']={'truncated':reader.truncated,'unavailable_sections':reader.unavailable,
            'optional_unavailable_sections':reader.optional_unavailable,
            'count_semantics':'Canonical records, source facts and reference geometries are separate populations; no inferred physical plant count.'}
        result['status']='partial' if reader.unavailable or reader.truncated or unresolved else 'ok'
        return result
    finally:
        if owned:engine.dispose()


def full_basin_hpp_inventory(engine=None):
    """Selector projection uses reviewed drainage membership, not legacy regions."""
    result=basin_coverage(engine)
    proof={m['entity_id']:m for m in result.get('membership_proof',[])}
    entities=[{**row,'membership_basis':proof[row['entity_id']].get('membership_basis'),
        'country_code':proof[row['entity_id']].get('country_code') or {'China':'CN','Kazakhstan':'KZ'}.get(proof[row['entity_id']].get('country')),
        'facility_scope':proof[row['entity_id']].get('facility_scope'),
        'lifecycle_status':proof[row['entity_id']].get('lifecycle_status')}
        for row in result.get('canonical_members',[]) if row['entity_type']=='hydropower_plant']
    return {'status':result['status'],'scope':result['scope_name'],'scope_code':'ili-balkhash-full',
        'entities':entities,'counts':{'hydropower_plants':len(entities),'canonical_hpp_records':len(entities),
            'distinct_physical_plants':None,
            'planned_project_records':sum(str(e.get('lifecycle_status') or '').startswith('PLANNED') for e in entities)},
        'coverage':result.get('coverage',{}),
        'gaps':result['gaps'],'observational_coverage_complete':False,
        'limitations':['Only source-reviewed full drainage members are listed; unlocated legacy records remain in all-inventory.',
            'Cascade aggregates and distinct canonical records are not counts of physical plants.']}
