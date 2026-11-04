"""Exact-membership Ili-Balkhash inventory; counts describe canonical records."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

from .assessment_evidence import _Reader, _base, _interpretation_registry, LIMIT
from backend.eo.archive_analysis import BALKHASH_ENTITY_ID, ILI_ENTITY_ID

SCOPE_NAME = 'Ili-Balkhash Basin — Kazakhstan'
SOURCE_PUBLICATION = Path(__file__).resolve().parents[2] / 'data/assessment_context/ili_balkhash_hpp_sources.json'


def _public_satellite_metadata(value):
    """Keep source URLs/checksums while omitting server filesystem locators."""
    if isinstance(value, dict):
        return {key:_public_satellite_metadata(item) for key,item in value.items()
                if key not in {'path','paths','archive_path','local_path','filename','file_path'}
                and not key.endswith('_path')}
    if isinstance(value, list):
        return [_public_satellite_metadata(item) for item in value]
    return value


@lru_cache(maxsize=2)
def _read_memberships(path, mtime, size):
    if size > 2_000_000:
        return {}
    payload = json.loads(Path(path).read_text(encoding='utf-8'))
    if payload.get('schema_version')!='ili-balkhash-hpp-evidence/v1':
        return {}
    sources = {s['source_id']:s for s in payload.get('sources',[])}
    memberships = {}
    for fact in payload.get('facts',[]):
        if (fact.get('metadata') or {}).get('country_code') not in (None,'KZ'):
            continue
        source = sources.get(fact.get('source_id'))
        if source and fact.get('entity_id') and fact.get('evidence_id') and fact.get('source_locator'):
            memberships.setdefault(fact['entity_id'],[]).append({
                'source_id':fact['source_id'],'evidence_id':fact['evidence_id'],'source_url':source.get('url')})
    return memberships


def _source_memberships():
    try:
        stat=SOURCE_PUBLICATION.stat()
        return _read_memberships(str(SOURCE_PUBLICATION.resolve()),stat.st_mtime_ns,stat.st_size)
    except (OSError,ValueError,KeyError,TypeError):
        return {}


def pilot_inventory(engine=None):
    owned = engine is None
    if owned:
        from .service import engine as create_engine
        engine = create_engine()
    try:
        reader=_Reader(engine)
        result=_base()
        result['scope']=SCOPE_NAME
        result['scope_code']='ili-balkhash'
        entities=reader.rows('pilot_entities', '''SELECT DISTINCT e.entity_id,e.canonical_name,e.entity_type
            FROM dim_entity e JOIN bridge_hydro_scope_entity b ON b.entity_id=e.entity_id
            WHERE b.scope_name=:scope AND e.entity_type='hydropower_plant'
            ORDER BY e.canonical_name,e.entity_id LIMIT :limit''',{'scope':SCOPE_NAME,'limit':LIMIT+1})
        for entity in entities:
            entity['membership_basis']='EXPLICIT_SCOPE_BRIDGE'
            entity['membership_evidence']=[{'table':'bridge_hydro_scope_entity','scope_name':SCOPE_NAME}]
        memberships=_source_memberships()
        missing=set(memberships)-{e['entity_id'] for e in entities}
        if missing:
            rows=reader.rows('pilot_source_memberships', '''SELECT DISTINCT e.entity_id,e.canonical_name,e.entity_type,
                p.evidence_id,p.source_id,s.url AS source_url FROM dim_entity e
                JOIN fact_pilot_evidence p ON p.entity_id=e.entity_id
                JOIN pilot_evidence_source s ON s.source_id=p.source_id
                WHERE e.entity_type='hydropower_plant' AND e.entity_id IN :ids
                ORDER BY e.entity_id,p.evidence_id LIMIT :limit''',{'ids':sorted(missing),'limit':LIMIT+1},expanding=('ids',),optional=True)
            additions={}
            for row in rows:
                expected=memberships[row['entity_id']]
                if not any(r['source_id']==row['source_id'] and r['evidence_id']==row['evidence_id']
                           and r['source_url']==row['source_url'] for r in expected):
                    continue
                additions.setdefault(row['entity_id'],{
                    'entity_id':row['entity_id'],'canonical_name':row['canonical_name'],'entity_type':row['entity_type'],
                    'membership_basis':'CURATED_PILOT_SOURCE_MEMBERSHIP','membership_evidence':[]})['membership_evidence'].append({
                        'source_id':row['source_id'],'evidence_id':row['evidence_id'],'source_url':row['source_url']})
            entities.extend(additions.values())
        entities.sort(key=lambda e:(e['canonical_name'],e['entity_id']))
        ids=[e['entity_id'] for e in entities]
        aliases=_interpretation_registry()['aliases']
        links=[a for a in aliases if a.get('classification')=='CONFIRMED_SAME_SOURCE_RECORD'
               and a.get('equivalence_type')=='SAME_SOURCE_REGISTRY_RECORD'
               and (a.get('evidence') or {}).get('capacity_consistent') is True
               and (a.get('evidence') or {}).get('bin_verified_against_original') is True
               and (a.get('alias_entity_id') in ids or a.get('canonical_entity_id') in ids)]
        for entity in entities:
            entity['source_record_alias_ids']=sorted({a['alias_entity_id'] for a in links if a['canonical_entity_id']==entity['entity_id']})
            entity['source_record_canonical_id']=next((a['canonical_entity_id'] for a in links if a['alias_entity_id']==entity['entity_id']),None)
        counts={'hydropower_plants':len(entities),'canonical_hpp_records':len(entities),
                'distinct_physical_plants':None,'source_record_equivalence_links':len(links),
                'listed_source_record_aliases':sum(e['source_record_canonical_id'] is not None for e in entities)}
        for key,table in (
            ('annual_generation_records','fact_hydropower_generation_annual'),
            ('quarterly_generation_records','fact_hydropower_generation_quarterly'),
            ('workforce_records','fact_hydropower_workforce'),('tariff_records','fact_hydropower_tariff'),
            ('hydrology_links','bridge_hpp_hydrology_station'),('pilot_evidence_records','fact_pilot_evidence')):
            column='hpp_entity_id' if key=='hydrology_links' else 'entity_id' if key=='pilot_evidence_records' else 'station_entity_id'
            rows=reader.rows(key,f'SELECT count(*) AS n FROM {table} WHERE {column} IN :ids',{'ids':ids},expanding=('ids',),optional=key=='pilot_evidence_records')
            counts[key]=rows[0]['n'] if rows else None
        rows=reader.rows('basin_observations', '''SELECT count(*) AS n FROM fact_observation
            WHERE entity_id IN (SELECT entity_id FROM bridge_hydro_scope_entity WHERE scope_name=:scope)''',{'scope':SCOPE_NAME})
        counts['observations']=rows[0]['n'] if rows else None
        satellite_ids=[BALKHASH_ENTITY_ID,ILI_ENTITY_ID]
        satellite_counts=reader.rows('pilot_satellite_counts', '''SELECT count(*) AS months,
            count(DISTINCT job_id) AS jobs FROM pilot_satellite_month
            WHERE canonical_entity_id IN :ids''', {'ids':satellite_ids},expanding=('ids',),optional=True)
        scene_counts=reader.rows('pilot_satellite_scene_counts', '''SELECT count(DISTINCT b.scene_id) AS scenes,
            count(*) AS associations, sum(CASE WHEN b.used_in_composite THEN 1 ELSE 0 END) AS used_associations
            FROM bridge_pilot_satellite_scene b JOIN pilot_satellite_month m
            ON m.job_id=b.job_id AND m.month=b.month WHERE m.canonical_entity_id IN :ids''',
            {'ids':satellite_ids},expanding=('ids',),optional=True)
        counts.update(satellite_months=satellite_counts[0]['months'] if satellite_counts else None,
            satellite_jobs=satellite_counts[0]['jobs'] if satellite_counts else None,
            satellite_catalogue_scenes=scene_counts[0]['scenes'] if scene_counts else None,
            satellite_scene_associations=scene_counts[0]['associations'] if scene_counts else None,
            satellite_used_scene_associations=(scene_counts[0]['used_associations'] or 0) if scene_counts else None)
        satellite_months=reader.rows('pilot_satellite_months', '''SELECT * FROM pilot_satellite_month
            WHERE canonical_entity_id IN :ids ORDER BY month DESC,job_id LIMIT :limit''',
            {'ids':satellite_ids,'limit':LIMIT+1},expanding=('ids',),optional=True)
        for month in satellite_months:
            month['metadata']=_public_satellite_metadata(json.loads(month.pop('metadata_json')))
        result['satellite_archive']={
            'status':'available' if satellite_counts and scene_counts else 'unavailable',
            'months':satellite_months,
            'count_semantics':'Monthly AOI composites; catalogue scenes may contribute no selected pixels.',
            'limitations':['Requested AOIs are not equivalent to the entire lake, delta or river.',
                'COMPUTED_UNVALIDATED is not scientific validation or an operating hydropower observation.']}
        result.update(entities=entities,counts=counts,coverage={
            'truncated':reader.truncated,'unavailable_sections':reader.unavailable,
            'optional_unavailable_sections':reader.optional_unavailable,'entity_list_limit':LIMIT,
            'membership_method':'EXACT_SCOPE_BRIDGE_OR_CURATED_SOURCE_PROOF',
            'count_semantics':'Canonical records; source aliases and aggregate plant records are not distinct physical plants.',
            'observation_scope':'All exact basin bridge members; generation/workforce/tariff counts use listed HPP IDs.'},
            limitations=['Source-record aliases are retained and labelled; they are not physical-plant equivalence.',
                'A shared organization, name or nearby coordinates does not establish basin membership.',
                'Unit and attribution restrictions remain available in each entity dossier.',
                'No causal social, economic or hydrological effect is established by basin membership.'])
        result['status']='partial' if reader.unavailable or reader.truncated else 'ok'
        return result
    finally:
        if owned: engine.dispose()
