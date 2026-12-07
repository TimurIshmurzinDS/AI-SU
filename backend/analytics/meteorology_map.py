"""Source-qualified meteorological entities; no hydrological-station fabrication."""
import hashlib
import json
import math
import re
from pathlib import Path
from sqlalchemy import text
from shapely.geometry import Point, shape
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
NAMESPACE = 'kazhydromet-public-daily-meteorology'


def station_feature(row, boundary_sha, boundary, *, membership=None):
    metadata = row['metadata']
    if isinstance(metadata, str): metadata = json.loads(metadata)
    reviewed_membership = bool(membership and membership.get('entity_id') == row['entity_id']
        and membership.get('scope_id') == 'balkhash-alakol-kz-v1'
        and membership.get('boundary_sha256') == boundary_sha and membership.get('membership_basis'))
    if metadata.get('source_namespace') != NAMESPACE:
        return None
    if metadata.get('boundary_sha256') != boundary_sha and not reviewed_membership:
        return None
    coordinates = metadata.get('coordinates')
    if not isinstance(coordinates, list) or len(coordinates) != 2:
        return None
    if any(isinstance(v, bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in coordinates):
        return None
    lon, lat = coordinates
    if not (-180 <= lon <= 180 and -90 <= lat <= 90) or not boundary.covers(Point(lon,lat)):
        return None
    entity_id = row['entity_id']
    if not re.fullmatch(r'[A-Za-z0-9_-]+', entity_id): return None
    return {'id':'dwh:meteorology:'+entity_id,'iri':'https://aiforenergy.kz/id/entity/'+entity_id,
        'canonical_entity_id':entity_id,'label':row['canonical_name'],'type':'meteorological_station',
        'category':'station','category_label':'Метеостанция','lat':lat,'lon':lon,
        'source':'Kazhydromet public meteorological archive','source_kind':'dwh',
        'dataset':'kazhydromet_meteorological_entities','dataset_label':'Метеостанции Казгидромета',
        'geometry_type':'Point','properties':[
            {'key':'basin_id','label':'Бассейн карты','value':'BALKHASH_ALAKOL'},
            {'key':'membership_method','label':'Основание включения','value':membership['membership_basis'] if reviewed_membership else 'POINT_IN_REVIEWED_ILI_BALKHASH_BOUNDARY'},
            {'key':'station_type','label':'Тип станции','value':'meteorological_station'},
            {'key':'source_station_code','label':'Код источника','value':metadata.get('provider_station_code')},
            {'key':'coordinate_source','label':'Источник координат','value':metadata.get('coordinate_source')},
            {'key':'boundary_sha256','label':'Граница бассейна','value':boundary_sha}]}


def meteorology_map_features(engine_factory, limit=1000):
    from .basin_scope import load_scope, checked_artifact, KAZAKHSTAN_SCOPE
    scope = load_scope(KAZAKHSTAN_SCOPE)
    boundary = unary_union([shape(f['geometry']) for f in checked_artifact(scope['boundary'])['features']])
    expected = scope['boundary']['sha256']
    engine = engine_factory()
    try:
        with engine.connect() as c:
            rows = c.execute(text("""SELECT e.entity_id,e.canonical_name,e.metadata,
              b.scope_id,b.boundary_sha256,b.membership_basis FROM dim_entity e
              JOIN bridge_basin_scope_entity b ON b.entity_id=e.entity_id
              WHERE e.entity_type='meteorological_station' AND e.metadata->>'source_namespace'=:source
              AND b.scope_id=:scope AND b.boundary_sha256=:sha
              ORDER BY e.entity_id LIMIT :limit"""), {'source':NAMESPACE,'scope':KAZAKHSTAN_SCOPE,
              'sha':expected,'limit':max(1,min(limit,1000))}).mappings()
            return [feature for row in rows if (feature := station_feature(row,expected,boundary,membership=row))]
    finally: engine.dispose()
