"""Checked analytical geometry contract; never infer scope from an output folder."""
from pathlib import Path
import hashlib
import json
import math

from pyproj import Transformer
from rasterio.transform import from_origin
from shapely import make_valid
from shapely.geometry import shape
from shapely.ops import transform, unary_union

ROOT=Path(__file__).resolve().parents[1]
LEGACY_SCOPE='ili-balkhash-connected-v1'


def load_analysis_scope(path=None, *, root=ROOT, resolution=300):
    root=Path(root).resolve()
    if not isinstance(resolution,(int,float)) or not math.isfinite(resolution) or resolution<=0:
        raise ValueError('Positive finite resolution required')
    legacy=path is None
    path=root/'data/assessment_context/ili-balkhash-full-scope.json' if legacy else Path(path)
    if not path.is_absolute():path=root/path
    manifest=json.loads(path.read_text(encoding='utf8'))
    scope_id=LEGACY_SCOPE if legacy else manifest.get('scope_id')
    if not isinstance(scope_id,str) or not scope_id.strip():raise ValueError('Explicit scope_id required')
    if legacy:
        reference=json.loads((root/'data/assessment_context/ili-balkhash-full-reference.json').read_text(encoding='utf8'))
        if reference['boundary_sha256']!=manifest['boundary']['sha256']:raise ValueError('Reference boundary checksum mismatch')
        zone_spec=next(a for a in reference['artifacts'] if a['source_name']=='HydroBASINS' and a.get('level')==7)
    else:zone_spec=manifest.get('zones',{})

    def checked(spec):
        if not spec.get('sha256') or not spec.get('path'):raise ValueError('Geometry path and fingerprint required')
        location=(root/spec['path']).resolve()
        if not location.is_relative_to(root):raise ValueError('Geometry path escapes project')
        raw=location.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=spec['sha256']:raise ValueError('Geometry checksum mismatch')
        data=json.loads(raw)
        if data.get('type')!='FeatureCollection' or not data.get('features'):raise ValueError('Nonempty geometry collection required')
        return location,data['features']

    boundary_path,features=checked(manifest['boundary'])
    basin=unary_union([shape(f['geometry']) for f in features])
    if basin.is_empty or not basin.is_valid or basin.geom_type not in ('Polygon','MultiPolygon'):
        raise ValueError('Reviewed boundary must be a valid polygon')
    zones_path,zones=checked(zone_spec)
    zone_id_field=zone_spec.get('zone_id_field','HYBAS_ID')
    if not isinstance(zone_id_field,str) or any(f.get('properties',{}).get(zone_id_field) is None for f in zones):
        raise ValueError('Declared zone identity field missing')
    zones=sorted(zones,key=lambda f:str(f['properties'][zone_id_field]))
    identifiers=[str(f['properties'][zone_id_field]) for f in zones]
    if len(zones)!=zone_spec.get('count') or len(set(identifiers))!=len(zones):
        raise ValueError('Zone count or identity mismatch')
    polygons=[make_valid(shape(f['geometry'])) for f in zones]
    if any(p.is_empty or not p.is_valid or p.geom_type not in ('Polygon','MultiPolygon') for p in polygons):
        raise ValueError('Invalid analytical zone')
    merged=unary_union(polygons);tolerance=max(1e-9,basin.area*1e-9)
    if merged.symmetric_difference(basin).area>tolerance or sum(p.area for p in polygons)-merged.area>tolerance:
        raise ValueError('Analytical zones do not form boundary partition')
    projection=Transformer.from_crs(4326,6933,always_xy=True).transform
    west,south,east,north=transform(projection,basin).bounds
    west,south=math.floor(west/resolution)*resolution,math.floor(south/resolution)*resolution
    east,north=math.ceil(east/resolution)*resolution,math.ceil(north/resolution)*resolution
    profile={'driver':'GTiff','crs':'EPSG:6933','transform':from_origin(west,north,resolution,resolution),
             'width':round((east-west)/resolution),'height':round((north-south)/resolution),
             'count':1,'dtype':'float32','nodata':-9999.0,'compress':'deflate','tiled':True}
    return {'scope_id':scope_id,'manifest_path':path,'manifest':manifest,'boundary_path':boundary_path,
            'boundary_sha256':manifest['boundary']['sha256'],'basin':basin,'zones_path':zones_path,
            'zones':zones,'zone_count':len(zones),'zone_ids':identifiers,'zone_id_field':zone_id_field,'profile':profile,
            'aggregate_id':'ili-balkhash-full-basin' if scope_id==LEGACY_SCOPE else scope_id+'-basin'}
