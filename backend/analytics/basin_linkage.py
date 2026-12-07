"""Bounded, exact-node access to reviewed source topology and coverage counts."""
import json
from .assessment_evidence import _Reader,_base
from .basin_scope import config,load_scope,DEFAULT_SCOPE, LEGACY_SCOPE

SCOPE_ID='ili-balkhash-connected-v1'


def _public(value):
    if isinstance(value,dict):
        return {k:_public(v) for k,v in value.items() if k not in {'path','paths','filename'} and not k.endswith('_path')}
    if isinstance(value,list):return [_public(v) for v in value]
    return value


def basin_linkage(node_id=None,limit=50,offset=0,engine=None,*,scope_id=DEFAULT_SCOPE):
    config(scope_id)
    if scope_id!=LEGACY_SCOPE:load_scope(scope_id)
    if type(limit) is not int or not 1<=limit<=100:raise ValueError('limit must be between 1 and 100')
    if type(offset) is not int or not 0<=offset<=100000:raise ValueError('offset must be between 0 and 100000')
    if node_id is not None and (not isinstance(node_id,str) or not 1<=len(node_id)<=512):
        raise ValueError('node_id must contain 1 to 512 characters')
    owned=engine is None
    if owned:
        from .service import engine as create_engine
        engine=create_engine()
    try:
        reader=_Reader(engine);params={'scope':scope_id,'node':node_id,'limit':limit+1,'offset':offset}
        result=_base();result.update(scope_id=scope_id,node_id=node_id,edges=[],incident_count=None,
            limit=limit,offset=offset,has_more=False,documentary_edges=[],documentary_count=None,
            documentary_has_more=False,documentary_semantics='Independent documentary source relations; not physical NEXT_DOWN routing. Table has no scope column; exact endpoint ID only.')
        grouped=reader.rows('topology_stats','''SELECT predicate,count(*) AS edges FROM bridge_reviewed_basin_topology
            WHERE scope_id=:scope GROUP BY predicate ORDER BY predicate LIMIT 201''',params)
        result['predicate_counts']={r['predicate']:r['edges'] for r in grouped}
        result['total_edges']=sum(r['edges'] for r in grouped) if 'topology_stats' not in reader.unavailable else None
        result['sources']=reader.rows('source_context','''SELECT source_name,source_asset_id,source_sha256,
            boundary_sha256,count(*) AS reference_features FROM reviewed_basin_reference_feature
            WHERE scope_id=:scope GROUP BY source_name,source_asset_id,source_sha256,boundary_sha256
            ORDER BY source_name,source_asset_id LIMIT 201''',params,optional=True)
        if node_id is not None:
            counts=reader.rows('incident_count','''SELECT count(*) AS n FROM bridge_reviewed_basin_topology
                WHERE scope_id=:scope AND (subject_id=:node OR object_id=:node)''',params)
            result['incident_count']=counts[0]['n'] if counts else None
            rows=reader.rows('incident_edges','''SELECT subject_id,predicate,object_id,evidence_json,edge_sha256
                FROM bridge_reviewed_basin_topology WHERE scope_id=:scope AND (subject_id=:node OR object_id=:node)
                ORDER BY subject_id,predicate,object_id LIMIT :limit OFFSET :offset''',params)
            result['has_more']=len(rows)>limit
            for row in rows[:limit]:
                raw=row.pop('evidence_json')
                row['evidence']=_public(json.loads(raw) if isinstance(raw,str) else raw)
                result['edges'].append(row)
            documentary_scope=(' AND EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.scope_id=:scope AND b.entity_id=hpp_entity_id) AND EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.scope_id=:scope AND b.entity_id=water_entity_id)' if scope_id!=LEGACY_SCOPE else '')
            documentary_count=reader.rows('documentary_count','''SELECT count(*) AS n FROM reviewed_hpp_water_link
                WHERE (hpp_entity_id=:node OR water_entity_id=:node)'''+documentary_scope,params,optional=True)
            result['documentary_count']=documentary_count[0]['n'] if documentary_count else None
            documentary=reader.rows('documentary_edges','''SELECT link_id,hpp_entity_id,water_entity_id,
                relation_type,source_id,source_url,source_sha256,source_locator FROM reviewed_hpp_water_link
                WHERE (hpp_entity_id=:node OR water_entity_id=:node)'''+documentary_scope+'''
                ORDER BY link_id LIMIT :limit OFFSET :offset''',params,optional=True)
            result['documentary_has_more']=len(documentary)>limit
            for row in documentary[:limit]:
                result['documentary_edges'].append({**row,'causal_inference_allowed':False,
                    'semantics':'DOCUMENTED_SOURCE_RELATION_NOT_MEASURED_FLOW_OR_TOPOLOGY'})
        hpp_scope=(' WHERE EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.scope_id=:scope AND b.entity_id=hpp_entity_id) AND EXISTS (SELECT 1 FROM bridge_basin_scope_entity b WHERE b.scope_id=:scope AND b.entity_id=water_entity_id)' if scope_id!=LEGACY_SCOPE else '')
        hpp=reader.rows('hpp_water_stats','''SELECT relation_type,count(*) AS links,
            count(DISTINCT hpp_entity_id) AS hpp_entities FROM reviewed_hpp_water_link'''+hpp_scope+'''
            GROUP BY relation_type ORDER BY relation_type LIMIT 201''',params,optional=True)
        satellites=reader.rows('satellite_stats','''SELECT count(*) AS associations,count(DISTINCT job_id) AS jobs,
            count(DISTINCT canonical_entity_id) AS entities FROM reviewed_basin_satellite_month
            WHERE scope_id=:scope''',params,optional=True)
        result['optional_tables']={
            'hpp_water':{'status':'unavailable' if 'hpp_water_stats' in reader.optional_unavailable else 'available',
                'counts':hpp,'scope_semantics':'Both endpoint IDs are reviewed members of the requested scope.' if scope_id!=LEGACY_SCOPE else 'All rows of reviewed_hpp_water_link; table has no basin scope column.'},
            'satellite':{'status':'unavailable' if 'satellite_stats' in reader.optional_unavailable else 'available',
                'counts':satellites[0] if satellites else None,'scope_id':scope_id}}
        result['coverage']={'unavailable_sections':reader.unavailable,'optional_unavailable_sections':reader.optional_unavailable,
            'truncated':reader.truncated,'semantics':'Source topology, documented HPP links and satellite spatial associations are distinct evidence types.'}
        result['limitations']=['Source NEXT_DOWN is reference routing, not measured flow or impact.',
            'No incident edges are returned without an exact node_id.',
            'Satellite association is not hydrological or causal connectivity.']
        if reader.unavailable:result['status']='unavailable' if 'topology_stats' in reader.unavailable else 'partial'
        elif reader.truncated:result['status']='partial'
        return result
    finally:
        if owned:engine.dispose()
