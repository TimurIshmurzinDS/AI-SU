"""Bounded GeoJSON access to the reviewed, complete reference drainage layer."""
from __future__ import annotations
import json
from .assessment_evidence import _Reader

SCOPE_ID='ili-balkhash-connected-v1'
FEATURE_TYPES=frozenset({'subbasin_l7','subbasin_l12','river_reach','lake_polygon','reservoir_polygon'})


def basin_reference(engine=None, *, feature_type=None, limit=50, offset=0):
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
        params={'scope':SCOPE_ID,'limit':limit+1,'offset':offset}
        if feature_type is not None:
            where+=' AND feature_type=:feature_type';params['feature_type']=feature_type
        counts=reader.rows('reference_count',f'SELECT count(*) AS n FROM reviewed_basin_reference_feature WHERE {where}',params)
        rows=reader.rows('reference_features',f'''SELECT reference_feature_id,source_name,source_feature_id,
            feature_type,geometry,properties,source_asset_id,source_sha256,boundary_sha256,membership_method
            FROM reviewed_basin_reference_feature WHERE {where}
            ORDER BY feature_type,reference_feature_id LIMIT :limit OFFSET :offset''',params)
        features=[]
        for row in rows[:limit]:
            geometry=row.pop('geometry');properties=row.pop('properties')
            features.append({'type':'Feature','id':row['reference_feature_id'],
                'geometry':json.loads(geometry) if isinstance(geometry,str) else geometry,
                'properties':{**row,'source_properties':json.loads(properties) if isinstance(properties,str) else properties}})
        return {'type':'FeatureCollection','status':'unavailable' if reader.unavailable else 'ok',
            'scope_id':SCOPE_ID,'feature_type':feature_type,'count':counts[0]['n'] if counts else None,
            'returned_count':len(features),'limit':limit,'offset':offset,'has_more':len(rows)>limit,
            'features':features,'unavailable_sections':reader.unavailable,
            'count_semantics':'Reference source geometries, not canonical objects or monitoring stations.',
            'limitations':['Source geometry is preserved and may cross the scope boundary.',
                'River discharge properties are model estimates, not observations.',
                'Lake intersection is not evidence of flow connectivity.']}
    finally:
        if owned:engine.dispose()
