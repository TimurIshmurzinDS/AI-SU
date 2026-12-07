"""Named documentary relations and explicitly non-hydraulic spatial neighbours."""
import json
import math
import time
from functools import lru_cache
from pyproj import CRS, Transformer
from shapely.geometry import Point, box
from shapely.ops import transform
from sqlalchemy import text
from . import hydro_service as hydro
from .basin_scope import DEFAULT_SCOPE, load_scope, checked_artifact
from shapely.ops import unary_union


def _json(value):
    return json.loads(value) if isinstance(value,str) else (value or {})


def project_relations(selected, documents, associations, entities, sources, observations, active_relations=None):
    result=[]
    for row in documents:
        a,b=row['hpp_entity_id'],row['water_entity_id']
        if not selected.intersection({a,b}) or a not in entities or b not in entities:
            continue
        if not row.get('source_url') or not row.get('source_sha256'):
            continue
        result.append({'id':row['link_id'],'relation_type':row['relation_type'],
            'source_id':a,'source_label':entities[a]['canonical_name'],
            'target_id':b,'target_label':entities[b]['canonical_name'],
            'evidence_type':'EXPLICIT_ARCHIVED_DOCUMENT','causal_inference_allowed':False,
            'provenance':{k:row.get(k) for k in ('source_url','source_id','source_sha256','source_locator')},
            'quantitative_flow_inference_allowed':False})
    for row in associations:
        a,b,via=row['hpp_entity_id'],row['station_entity_id'],row['river_entity_id']
        if not selected.intersection({a,b,via}) or not all(x in entities for x in (a,b,via)):
            continue
        if not entities[a].get('scope_member',True) or not entities[b].get('scope_member',True):
            continue
        if row.get('derivation_method')!='SHARED_SOURCE_BACKED_CANONICAL_RIVER':
            continue
        evidence=_json(row['evidence']);proof=[]
        for key in ('hpp_river_relation','station_river_relation'):
            relation=evidence.get(key,{})
            metadata=relation.get('metadata',{})
            backed=(metadata.get('source_backed') is True or
                (metadata.get('semantic_origin')=='source_tabular_explicit'
                 and bool(metadata.get('source_field')) and bool(metadata.get('source_name'))
                 and metadata.get('source_backed') is not False))
            if not relation.get('relation_id') or not backed:
                break
            if active_relations is not None:
                active=active_relations.get(relation['relation_id'])
                expected_subject=a if key=='hpp_river_relation' else b
                if not active or (active['subject_entity_id'],active['predicate'],active['object_entity_id'])!=(expected_subject,'LOCATED_ON',via):
                    break
                if _json(active.get('metadata')) != metadata:
                    # A stale bridge snapshot must not override changed/revoked current source proof.
                    break
            locator=metadata.get('source_locator') or {}
            source_name=metadata.get('source_name') or locator.get('source_name')
            source=sources.get(source_name,{})
            url=source.get('base_url')
            if not source_name:
                break
            proof.append({'canonical_relation_id':relation['relation_id'],
                'source_name':source_name,'source_url':url,'source_locator':locator,
                'source_access':'PUBLIC_URL' if url else 'LOCAL_SOURCE_NO_PUBLISHED_URL',
                'source_documents':source.get('documents',[]),
                'derivation_method':metadata.get('derivation_method')})
        if len(proof)!=2:
            continue
        result.append({'id':row['link_id'],'relation_type':'SHARED_SOURCE_BACKED_CANONICAL_RIVER',
            'source_id':a,'source_label':entities[a]['canonical_name'],
            'target_id':b,'target_label':entities[b]['canonical_name'],
            'via_entity_id':via,'via_label':entities[via]['canonical_name'],
            'via_scope_membership':entities[via].get('scope_member',True),
            'via_geometry_identity_confirmed':False,
            'station_role':row['station_role'],'evidence_type':'SOURCE_BACKED_CANONICAL_ASSOCIATION',
            'provenance':{'source_url':proof[0]['source_url'],'evidence_chain':proof},
            'causal_inference_allowed':False,'quantitative_flow_inference_allowed':False,
            'observations':observations.get(b,[])})
    return result


def spatial_neighbors(subject_id, geometry, candidates, radius_m, limit):
    center=geometry.representative_point()
    projector=Transformer.from_crs('EPSG:4326',CRS.from_proj4(
        f'+proj=aeqd +lat_0={center.y} +lon_0={center.x} +datum=WGS84 +units=m'),always_xy=True).transform
    selected=transform(projector,geometry)
    matches=[];seen=set()
    for row in candidates:
        if row['id']==subject_id or row['id'] in seen or not hydro.has_source_water_name(row.get('label')):
            continue
        seen.add(row['id'])
        distance=selected.distance(transform(projector,row['geometry']))
        if not math.isfinite(distance) or distance>radius_m:
            continue
        matches.append({k:v for k,v in row.items() if k!='geometry'} | {
            'distance_m':round(distance,1),'relation_type':'SPATIAL_INTERSECTION' if distance<0.01 else 'SPATIAL_NEARBY',
            'evidence_type':'GEOMETRIC_ONLY','causal_inference_allowed':False,
            'quantitative_flow_inference_allowed':False})
    matches.sort(key=lambda row:(row['distance_m'],row['id']))
    return {'items':matches[:limit],'truncated':len(matches)>limit,'matched_count':len(matches)}


@lru_cache(maxsize=2)
def _point_catalog(bucket):
    from .map_service import map_features
    return map_features(7000, include_relations=False)['features']


def _reference(row):
    source_url=row.get('name_source_url') or ('https://www.hydrosheds.org/products/hydrolakes'
        if row['feature_type'].casefold() in {'lake_polygon','reservoir_polygon'}
        else 'https://www.hydrosheds.org/products/hydrorivers')
    return {'id':str(row['reference_feature_id']),'reference_feature_id':str(row['reference_feature_id']),
        'label':row.get('feature_name'),'category':row['feature_type'].casefold(),
        'geometry':hydro._geometry(row),'source_url':source_url,
        'source_asset_id':row.get('source_asset_id'),'source_checksum':row.get('source_checksum')}


def _point_source_url(row):
    properties={p.get('key'):p.get('value') for p in row.get('properties',[]) if isinstance(p,dict)}
    for candidate in (row.get('source_url'),properties.get('source_url'),
                      properties.get('source_record_url'),properties.get('coordinate_source')):
        if isinstance(candidate,str) and candidate.startswith(('https://','http://')):
            return candidate
    return None


def object_relations(entity_id=None, reference_feature_id=None, radius_m=1500, limit=20):
    if bool(entity_id)==bool(reference_feature_id):
        raise ValueError('Specify exactly one canonical entity ID or reference feature ID')
    if not math.isfinite(radius_m) or not 1<=radius_m<=5000 or type(limit) is not int or not 1<=limit<=50:
        raise ValueError('Radius must be 1..5000 m; limit must be 1..50')
    selected_id=hydro._validate_entity_id(entity_id or reference_feature_id)
    scope=load_scope(DEFAULT_SCOPE)
    boundary=unary_union([hydro.shape(f['geometry']) for f in checked_artifact(scope['boundary'])['features']])
    points=_point_catalog(int(time.time()//300));selected=None;canonical=set();source_reference=None
    if reference_feature_id:
        for row in hydro._reference_feature_rows():
            if str(row['reference_feature_id'])==selected_id:
                selected=_reference(row);canonical=set(row.get('canonical_entity_ids') or [])
                if row['feature_type'].casefold() in {'lake_polygon','reservoir_polygon'}:
                    source_reference='HydroLAKES:'+str(row['source_feature_id'])
                break
    else:
        for row in points:
            if row.get('canonical_entity_id')==selected_id or row.get('id')==selected_id:
                selected={'id':selected_id,'label':row.get('label'),'geometry':Point(row['lon'],row['lat'])}
                canonical={row['canonical_entity_id']} if row.get('canonical_entity_id') else set()
                break
    if selected is None:
        return {'status':'NOT_FOUND','subject':{'id':selected_id},'relations':[],
            'spatial_neighbors':[],'blockers':['SOURCE_GEOMETRY_NOT_FOUND']}
    geometry=selected['geometry']
    if not boundary.intersects(geometry):
        return {'status':'OUTSIDE_SCOPE','subject':{'id':selected_id},'relations':[],
            'spatial_neighbors':[],'blockers':['OUTSIDE_REVIEWED_BALKHASH_ALAKOL_SCOPE']}
    geometry=geometry.intersection(boundary)
    minx,miny,maxx,maxy=geometry.bounds
    padlat=radius_m/110000;padlon=padlat/max(.2,math.cos(math.radians(geometry.centroid.y)))
    viewport=box(minx-padlon,miny-padlat,maxx+padlon,maxy+padlat)
    candidates=[]
    for row in hydro._spatial_candidates(viewport):
        if hydro._named_water_row(row) and boundary.intersects(hydro._geometry(row)):
            candidate=_reference(row);candidate['geometry']=candidate['geometry'].intersection(boundary)
            candidates.append(candidate)
    for row in points:
        point=Point(row['lon'],row['lat'])
        if viewport.covers(point) and boundary.covers(point):
            candidates.append({'id':row.get('canonical_entity_id') or row['id'],
                'canonical_entity_id':row.get('canonical_entity_id'),'label':row.get('label'),
                'category':row.get('category'),'geometry':point,'source':row.get('source'),
                'source_url':_point_source_url(row)})
    self_reference_ids=set()
    from .service import engine
    db=engine()
    try:
        with db.connect() as c:
            c.execute(text('SET TRANSACTION READ ONLY'))
            c.execute(text("SET LOCAL statement_timeout='8000ms'"))
            members={r['entity_id']:dict(r) for r in c.execute(text('''SELECT e.entity_id,e.canonical_name,e.entity_type
                FROM dim_entity e JOIN bridge_basin_scope_entity b USING(entity_id)
                WHERE b.scope_id=:scope AND b.boundary_sha256=:sha'''),
                {'scope':DEFAULT_SCOPE,'sha':scope['boundary']['sha256']}).mappings()}
            if source_reference:
                links=c.execute(text('''SELECT subject_id,evidence_json FROM bridge_reviewed_basin_topology
                    WHERE scope_id=:scope AND predicate='SOURCE_ID_HAS_REFERENCE_GEOMETRY'
                    AND object_id=:reference'''),{'scope':DEFAULT_SCOPE,'reference':source_reference}).mappings()
                for link in links:
                    proof=_json(link['evidence_json'])
                    if proof.get('boundary_sha256')==scope['boundary']['sha256'] and proof.get('match_method')=='STABLE_HYDROLAKES_ID':
                        canonical.add(link['subject_id'])
            for canonical_id in canonical:
                links=c.execute(text('''SELECT object_id,evidence_json FROM bridge_reviewed_basin_topology
                    WHERE scope_id=:scope AND predicate='SOURCE_ID_HAS_REFERENCE_GEOMETRY'
                    AND subject_id=:id'''),{'scope':DEFAULT_SCOPE,'id':canonical_id}).mappings()
                for link in links:
                    proof=_json(link['evidence_json'])
                    if (proof.get('boundary_sha256')==scope['boundary']['sha256']
                        and proof.get('match_method')=='STABLE_HYDROLAKES_ID'
                        and link['object_id'].startswith('HydroLAKES:')):
                        self_reference_ids.add('national:hydrolakes:'+link['object_id'].split(':',1)[1])
            documents=[dict(r) for r in c.execute(text('SELECT * FROM reviewed_hpp_water_link')).mappings()]
            associations=[dict(r) for r in c.execute(text('SELECT * FROM bridge_hpp_hydrology_station')).mappings()]
            for row in associations:
                if row['hpp_entity_id'] in members and row['station_entity_id'] in members and row['river_entity_id'] not in members:
                    via=c.execute(text('SELECT entity_id,canonical_name,entity_type FROM dim_entity WHERE entity_id=:id'),
                        {'id':row['river_entity_id']}).mappings().first()
                    if via:
                        members[via['entity_id']]={**dict(via),'scope_member':False}
            sources={r['source_name']:dict(r) for r in c.execute(text('SELECT source_name,base_url FROM dim_source')).mappings()}
            source_names={(_json(r['evidence']).get(key,{}).get('metadata',{}).get('source_name') or
                (_json(r['evidence']).get(key,{}).get('metadata',{}).get('source_locator') or {}).get('source_name'))
                for r in associations for key in ('hpp_river_relation','station_river_relation')}
            for name in sorted(n for n in source_names if n):
                docs=c.execute(text('''SELECT d.asset_id,d.original_filename,d.sha256,d.source_url
                    FROM dim_document d JOIN dim_source s USING(source_id)
                    WHERE s.source_name=:name ORDER BY d.asset_id LIMIT 20'''),{'name':name}).mappings()
                sources.setdefault(name,{'source_name':name,'base_url':None})['documents']=[dict(r) for r in docs]
            active={r['relation_id']:dict(r) for r in c.execute(text('''SELECT relation_id,subject_entity_id,predicate,object_entity_id,metadata
                FROM bridge_energy_relation WHERE relation_status='ACTIVE' AND predicate='LOCATED_ON' ''')).mappings()}
            station_ids={r['station_entity_id'] for r in associations if canonical.intersection(
                {r['hpp_entity_id'],r['station_entity_id'],r['river_entity_id']})}
            observations={}
            for station in sorted(station_ids):
                rows=c.execute(text('''SELECT p.parameter_name,p.canonical_unit AS unit,
                    min(f.observation_date) AS period_start,max(f.observation_date) AS period_end,
                    count(*) AS record_count,count(f.value_numeric) AS numeric_count
                    FROM fact_observation f JOIN dim_parameter p USING(parameter_id)
                    WHERE f.entity_id=:id GROUP BY p.parameter_id ORDER BY p.parameter_name'''),{'id':station}).mappings()
                observations[station]=[dict(r) for r in rows]
            relations=project_relations(canonical,documents,associations,members,sources,observations,active)
    finally:
        db.dispose()
    candidates=[row for row in candidates if row.get('canonical_entity_id') not in canonical
        and row.get('reference_feature_id') not in self_reference_ids]
    neighbors=spatial_neighbors(selected_id,geometry,candidates,radius_m,limit)
    return {'status':'OK','scope_id':DEFAULT_SCOPE,'subject':{'id':selected_id,'label':selected['label'],
        'canonical_entity_ids':sorted(canonical)},'relations':relations,'spatial_neighbors':neighbors['items'],
        'spatial_query':{'radius_m':radius_m,'limit':limit,'truncated':neighbors['truncated'],
            'matched_count':neighbors['matched_count'],'distance_method':'LOCAL_WGS84_AEQD_METRES',
            'distance_semantics':'APPROXIMATE_SOURCE_GEOMETRY_DISTANCE_NOT_SURVEYED',
            'point_catalog_cache_seconds':300,'exhaustive':False},
        'blockers':[] if relations else ['NO_EXACT_SOURCE_BACKED_CANONICAL_RELATION'],
        'limitations':['Same-river station association is not measured inflow or turbine flow.',
            'Spatial intersection or proximity is not hydraulic connectivity. Source routing remains in the archive.']}
