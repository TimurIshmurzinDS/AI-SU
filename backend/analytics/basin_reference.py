"""Bounded GeoJSON access to the reviewed, complete reference drainage layer."""
from __future__ import annotations
import json
import hashlib
from pathlib import Path
from .assessment_evidence import _Reader
from .basin_geometry_revision import apply_geometry_revision
from .basin_scope import config, load_scope, DEFAULT_SCOPE, checked_artifact, LEGACY_SCOPE

ROOT=Path(__file__).resolve().parents[2]
SCOPE_ID='ili-balkhash-connected-v1'
FEATURE_TYPES=frozenset({'analysis_zone','management_residual','subbasin_l7','subbasin_l12','river_reach','lake_polygon','reservoir_polygon'})
CONTEXT_PER_FEATURE_LIMIT=50


def _local_l7(limit,offset,unavailable):
    """Explicit archive fallback, never presented as live DWH data."""
    try:
        base=ROOT/'data/assessment_context'
        scope=json.loads((base/'ili-balkhash-full-scope.json').read_text(encoding='utf-8'))
        manifest=json.loads((base/'ili-balkhash-full-reference.json').read_text(encoding='utf-8'))
        if manifest['boundary_sha256']!=scope['boundary']['sha256']:return None
        artifact=next(a for a in manifest['artifacts'] if a['source_name']=='HydroBASINS' and a['level']==7)
        path=(ROOT/artifact['path']).resolve()
        if not path.is_relative_to(ROOT.resolve()) or path.stat().st_size>40_000_000:return None
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=artifact['sha256']:return None
        rows=json.loads(raw)['features']
        if len(rows)!=artifact['count']:return None
        rows=sorted(rows,key=lambda f:str(f['properties']['HYBAS_ID']))
        features=[]
        for row in rows[offset:offset+limit]:
            identifier=str(row['properties']['HYBAS_ID']);ref='HydroBASINS:'+identifier
            features.append({'type':'Feature','id':ref,'geometry':row['geometry'],'properties':{
                'reference_feature_id':ref,'source_feature_id':identifier,'source_name':'HydroBASINS',
                'feature_type':'subbasin_l7','source_properties':row['properties'],
                'source_asset_id':artifact['source_asset_id'],'source_sha256':artifact['source_sha256'],
                'boundary_sha256':manifest['boundary_sha256'],'membership_method':artifact['membership_method'],
                'identity_status':'SOURCE_REFERENCE_NOT_CANONICAL','geoai_context':[]}})
        apply_geometry_revision(features)
        return {'type':'FeatureCollection','status':'local_verified_publication','storage_origin':'LOCAL_ARCHIVE_NOT_LIVE_DWH',
            'scope_id':SCOPE_ID,'feature_type':'subbasin_l7','count':len(rows),'returned_count':len(features),
            'limit':limit,'offset':offset,'has_more':offset+limit<len(rows),'features':features,
            'unavailable_sections':unavailable,'count_semantics':'Source reference zones, not canonical entities.',
            'limitations':['DWH unavailable; geometry comes from a checksum-verified local publication.','Zone membership does not establish causal influence.']}
    except (OSError,ValueError,KeyError,StopIteration,TypeError):return None


def basin_reference(engine=None, *, feature_type=None, limit=50, offset=0, scope_id=DEFAULT_SCOPE):
    config(scope_id)
    scope_manifest=load_scope(scope_id) if scope_id!=LEGACY_SCOPE else None
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError('limit must be an integer between 1 and 100')
    if type(offset) is not int or not 0<=offset<=100000:
        raise ValueError('offset must be an integer between 0 and 100000')
    if feature_type is not None and (not isinstance(feature_type,str) or feature_type not in FEATURE_TYPES):
        raise ValueError('Unsupported basin reference feature type')
    owned=engine is None
    if owned:
        from .service import engine as create_engine
        engine=create_engine()
    try:
        reader=_Reader(engine)
        where='scope_id=:scope'
        params={'scope':scope_id,'limit':limit+1,'offset':offset}
        if scope_manifest:
            where+=' AND boundary_sha256=:boundary';params['boundary']=scope_manifest['boundary']['sha256']
        if feature_type=='analysis_zone':
            where+=" AND feature_type IN ('subbasin_l7','management_residual')"
        elif feature_type is not None:
            where+=' AND feature_type=:feature_type';params['feature_type']=feature_type
        counts=reader.rows('reference_count',f'SELECT count(*) AS n FROM reviewed_basin_reference_feature WHERE {where}',params)
        if reader.unavailable and feature_type=='subbasin_l7' and scope_id==LEGACY_SCOPE:
            fallback=_local_l7(limit,offset,reader.unavailable)
            if fallback:return fallback
        rows=reader.rows('reference_features',f'''SELECT reference_feature_id,source_name,source_feature_id,
            feature_type,geometry,properties,source_asset_id,source_sha256,boundary_sha256,membership_method
            FROM reviewed_basin_reference_feature WHERE {where}
            ORDER BY feature_type,reference_feature_id LIMIT :limit OFFSET :offset''',params)
        features=[]
        contexts={}
        if rows:
            context_rows=reader.rows('geoai_context','''WITH visible AS (
                SELECT f.reference_feature_id,f.metric,f.value_numeric,f.unit,
                f.boundary_sha256,f.metadata,f.asset_id,d.source_url,d.sha256,
                COUNT(*) OVER(PARTITION BY f.reference_feature_id) AS visible_total_count,
                ROW_NUMBER() OVER(PARTITION BY f.reference_feature_id ORDER BY f.metric,f.asset_id) AS context_rank
                FROM fact_basin_geoai_context f JOIN dim_document d ON d.asset_id=f.asset_id
                JOIN reviewed_basin_reference_feature r ON r.scope_id=f.scope_id
                  AND r.reference_feature_id=f.reference_feature_id AND r.boundary_sha256=f.boundary_sha256
                WHERE f.scope_id=:scope AND f.reference_feature_id IN :ids
                  AND f.metric NOT IN ('overture_place_count','intersecting_building_footprints')
                  AND LOWER(COALESCE(CAST(f.metadata ->> 'display_on_map' AS TEXT),'true')) NOT IN ('false','0')
                  AND NOT EXISTS (
                    SELECT 1 FROM fact_basin_geoai_context replacement
                    JOIN dim_document replacement_document ON replacement_document.asset_id=replacement.asset_id
                    WHERE replacement.scope_id=f.scope_id
                      AND replacement.reference_feature_id=f.reference_feature_id
                      AND replacement.boundary_sha256=f.boundary_sha256
                      AND replacement.metric=f.metric AND replacement.unit=f.unit
                      AND replacement.asset_id<>f.asset_id
                      AND replacement.metadata ->> 'supersedes_asset_id'=f.asset_id
                      AND replacement.metadata ->> 'period_start'=f.metadata ->> 'period_start'
                      AND replacement.metadata ->> 'period_end'=f.metadata ->> 'period_end'
                      AND LOWER(COALESCE(CAST(replacement.metadata ->> 'display_on_map' AS TEXT),'true')) NOT IN ('false','0')
                  )
                ) SELECT * FROM visible WHERE context_rank<=:context_limit
                ORDER BY reference_feature_id,context_rank''',
                {'scope':scope_id,'ids':[r['reference_feature_id'] for r in rows[:limit]],
                 'context_limit':CONTEXT_PER_FEATURE_LIMIT},expanding=('ids',),bounded=False,optional=True)
            for context in context_rows:
                if isinstance(context['metadata'],str):context['metadata']=json.loads(context['metadata'])
                contexts.setdefault(context['reference_feature_id'],[]).append(context)
        for row in rows[:limit]:
            geometry=row.pop('geometry');properties=row.pop('properties')
            context=contexts.get(row['reference_feature_id'],[])
            total=int(context[0]['visible_total_count']) if context else 0
            for entry in context:
                entry.pop('visible_total_count',None);entry.pop('context_rank',None)
            features.append({'type':'Feature','id':row['reference_feature_id'],
                'geometry':json.loads(geometry) if isinstance(geometry,str) else geometry,
                'properties':{**row,'source_properties':json.loads(properties) if isinstance(properties,str) else properties,
                    'geoai_context':context,
                    'geoai_context_projection':{'visible_total_count':total,'returned_count':len(context),
                        'omitted_count':total-len(context),'truncated':total>len(context),
                        'per_feature_limit':CONTEXT_PER_FEATURE_LIMIT,
                        'selection_policy':'WATER_ENERGY_DISPLAY_ON_MAP',
                        'status':'unavailable' if 'geoai_context' in reader.optional_unavailable else 'ok'}}})
        if scope_id==LEGACY_SCOPE:apply_geometry_revision(features)
        return {'type':'FeatureCollection','status':'unavailable' if reader.unavailable else 'ok',
            'scope_id':scope_id,'feature_type':feature_type,'count':counts[0]['n'] if counts else None,
            'returned_count':len(features),'limit':limit,'offset':offset,'has_more':len(rows)>limit,
            'features':features,'unavailable_sections':reader.unavailable,
            'optional_unavailable_sections':reader.optional_unavailable,
            'count_semantics':'Reference source geometries, not canonical objects or monitoring stations.',
            'limitations':['Analytical source geometry is preserved; explicitly marked display-only topology revisions may be applied. Geometries may cross the scope boundary.',
                'River discharge properties are model estimates, not observations.',
                'Lake intersection is not evidence of flow connectivity.']}
    finally:
        if owned:engine.dispose()
