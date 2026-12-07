"""Acquire targeted OSM context and clip true geometry to reviewed transboundary basin."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import requests
from shapely.geometry import Point, LineString, Polygon, MultiLineString, mapping, shape
from shapely.ops import polygonize_full, unary_union
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/basin-coverage/geoai-20261117/osm'
ENDPOINTS = ('https://overpass-api.de/api/interpreter',
             'https://overpass.private.coffee/api/interpreter',
             'https://overpass.kumi.systems/api/interpreter')


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def query(bounds,*,water_energy_only=False):
    west, south, east, north = bounds
    bbox = f'{south},{west},{north},{east}'
    selectors = ('[waterway~"^(dam|weir)$"]', '[power~"^(plant|generator)$"]["plant:source"="hydro"]',
                 '[power~"^(plant|generator)$"]["generator:source"="hydro"]', '[water="reservoir"]',
                 '[landuse="reservoir"]', '[place~"^(city|town|village|hamlet|isolated_dwelling)$"]')
    if water_energy_only:selectors=selectors[:-1]
    return '[out:json][timeout:150];(' + ''.join(f'nwr{s}({bbox});' for s in selectors) + ');out meta geom;'


def validate_response(payload):
    if payload.get('remark') or not isinstance(payload.get('elements'), list):
        raise ValueError('Incomplete Overpass response: ' + str(payload.get('remark', 'missing elements')))
    return payload


def coords(geometry):
    if not geometry or any('lon' not in p or 'lat' not in p for p in geometry):
        raise ValueError('Missing full geometry')
    return [(p['lon'], p['lat']) for p in geometry]


def polygon_rings(lines):
    if not lines:
        raise ValueError('No polygon rings')
    polys, cuts, dangles, invalid = polygonize_full(lines)
    if not cuts.is_empty or not dangles.is_empty or not invalid.is_empty or polys.is_empty:
        raise ValueError('Unclosed or invalid polygon member geometry')
    return unary_union(polys)


def element_geometry(element):
    kind, tags = element['type'], element.get('tags', {})
    if kind == 'node':
        return Point(element['lon'], element['lat'])
    if kind == 'way':
        points = coords(element.get('geometry'))
        polygon = tags.get('water') == 'reservoir' or tags.get('landuse') == 'reservoir' or tags.get('area') == 'yes'
        if polygon:
            if len(points) < 4 or points[0] != points[-1]:
                raise ValueError('Open polygon way')
            geom = Polygon(points)
        else:
            area_tags = tags.get('power') == 'plant' or 'place' in tags
            geom = Polygon(points) if len(points) >= 4 and points[0] == points[-1] and area_tags and tags.get('area') != 'no' else LineString(points)
    elif kind == 'relation':
        members = [m for m in element.get('members', []) if m['type'] == 'way']
        if not members or any(m['type'] == 'relation' for m in element.get('members', [])):
            raise ValueError('No ways or nested relation; unsupported geometry')
        if tags.get('type') == 'multipolygon' or tags.get('water') == 'reservoir' or tags.get('landuse') == 'reservoir':
            outer = [LineString(coords(m.get('geometry'))) for m in members if m.get('role', '') in ('outer', '')]
            inner = [LineString(coords(m.get('geometry'))) for m in members if m.get('role') == 'inner']
            geom = polygon_rings(outer)
            if inner:
                holes = polygon_rings(inner)
                if not geom.covers(holes):
                    raise ValueError('Inner ring outside outer')
                geom = geom.difference(holes)
        else:
            geom = MultiLineString([coords(m.get('geometry')) for m in members])
    else:
        raise ValueError('Unsupported OSM element')
    if not geom.is_valid or geom.is_empty:
        raise ValueError('Invalid or empty OSM geometry')
    return geom


def select_features(elements, basin):
    features, skipped, seen = [], [], set()
    for element in elements:
        ref = f"{element['type']}/{element['id']}"
        if ref in seen:
            continue
        seen.add(ref)
        try:
            geometry = element_geometry(element)
        except (KeyError, ValueError) as exc:
            skipped.append({'osm_ref': ref, 'reason': str(exc)})
            continue
        if not geometry.intersects(basin):
            continue
        clipped = geometry.intersection(basin)
        features.append({'type': 'Feature', 'id': ref, 'geometry': mapping(clipped), 'properties': {
            'osm_ref': ref, 'source_url': f'https://www.openstreetmap.org/{ref}',
            'osm_version': element.get('version'), 'osm_timestamp': element.get('timestamp'),
            'tags': element.get('tags', {}), 'geometry_clipped': not geometry.equals(clipped),
            'source': 'OpenStreetMap', 'license': 'ODbL-1.0',
            'semantics': 'MAPPED_CONTEXT_NOT_COMPLETE_CENSUS_OR_OPERATIONAL_STATUS'}})
    return features, skipped


def acquire(text):
    failures = []
    for attempt, endpoint in enumerate(ENDPOINTS):
        try:
            response = requests.post(endpoint, data={'data': text}, timeout=(15, 175),
                                     headers={'User-Agent': 'AI-For-Energy basin-context research/1.0'})
            response.raise_for_status()
            payload = validate_response(response.json())
            return response.content, payload, endpoint, failures
        except (requests.RequestException, ValueError) as exc:
            failures.append({'endpoint': endpoint, 'error': str(exc)})
            print(json.dumps(failures[-1]), flush=True)
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(json.dumps(failures))


def main(*,scope_manifest=None,output=None):
    from scripts.basin_analysis_scope import load_analysis_scope
    scope=load_analysis_scope(scope_manifest)
    if scope_manifest is not None and output is None:raise ValueError('Explicit scope requires isolated output')
    OUT=Path(output).resolve() if output is not None else globals()['OUT']
    boundary_path=scope['boundary_path'];basin=scope['basin']
    OUT.mkdir(parents=True, exist_ok=True)
    q = query(basin.bounds,water_energy_only=scope_manifest is not None)
    (OUT / 'query.overpassql').write_text(q, encoding='utf-8')
    raw = OUT / 'overpass-response.json'
    acquisition = OUT / 'acquisition.json'
    if raw.exists() and acquisition.exists():
        receipt = json.loads(acquisition.read_bytes())
        if digest(raw) != receipt['raw_sha256'] or receipt['query_sha256'] != digest(OUT / 'query.overpassql'):
            raise ValueError('Cached query/raw checksum mismatch')
        payload = validate_response(json.loads(raw.read_bytes()))
    else:
        content, payload, endpoint, failures = acquire(q)
        raw.write_bytes(content)
        receipt = {'retrieved_at_utc': datetime.now(timezone.utc).isoformat(), 'endpoint': endpoint,
                   'query_sha256': digest(OUT / 'query.overpassql'), 'raw_sha256': digest(raw),
                   'raw_bytes': raw.stat().st_size, 'failed_attempts': failures,
                   'osm_base_timestamp': payload.get('osm3s', {}).get('timestamp_osm_base')}
        save(acquisition, receipt)
    features, skipped = select_features(payload['elements'], basin)
    geojson = OUT / 'basin-osm-context.geojson'
    save(geojson, {'type': 'FeatureCollection', 'features': features})
    zones = scope['zones']
    geoms = [shape(f['geometry']) for f in features]
    tolerance = 1e-9  # degrees; only accommodates floating-point overlay roundoff
    tolerant_basin = basin.buffer(tolerance)
    if any(not tolerant_basin.covers(g) for g in geoms):
        raise ValueError('Clipped feature escapes basin beyond numerical tolerance')
    tree = STRtree(geoms)
    counts = [{'zone_id': str(z['properties'][scope['zone_id_field']]),
               'intersecting_features': len(tree.query(shape(z['geometry']), predicate='intersects'))} for z in zones]
    categories = Counter()
    for feature in features:
        tags = feature['properties']['tags']
        categories.update({'settlement': int('place' in tags),
                           'reservoir': int(tags.get('water') == 'reservoir' or tags.get('landuse') == 'reservoir'),
                           'dam_or_weir': int(tags.get('waterway') in ('dam', 'weir')),
                           'hydropower': int(tags.get('plant:source') == 'hydro' or tags.get('generator:source') == 'hydro')})
    report = {'schema_version': 'basin-osm-context-v1', **receipt, 'boundary_sha256': digest(boundary_path),
              'query_bbox': list(basin.bounds), 'selection': 'true_geometry_intersection_and_clip',
              'scope': scope['scope_id'],'scope_id':scope['scope_id'],'zones_sha256':digest(scope['zones_path']),
              'water_energy_only':scope_manifest is not None,
              'raw_elements': len(payload['elements']), 'basin_features': len(features),
              'counts_by_osm_type': dict(Counter(f['id'].split('/')[0] for f in features)),
              'overlapping_tag_category_counts': dict(categories),
              'skipped_geometry_elements': skipped, 'zones': counts,
              'geojson_sha256': digest(geojson), 'license': 'ODbL-1.0',
              'geometry_qa': {'all_valid': all(g.is_valid for g in geoms),
                              'all_within_basin_tolerance_degrees': tolerance,
                              'strict_covers_false_due_to_overlay_roundoff': sum(not basin.covers(g) for g in geoms)},
              'attribution': '© OpenStreetMap contributors',
              'license_url': 'https://www.openstreetmap.org/copyright',
              'complete_query_response': True, 'basin_census_completeness': None,
              'limitations': ['OSM mapping completeness unknown; absence is not zero infrastructure.',
                             'Tags do not establish operational status, capacity, or hydrological linkage.',
                             'Way and relation representations may refer to the same real-world object.',
                             'Zone intersection counts can overlap; no country classification inferred.']}
    save(OUT / 'manifest.json', report)
    print(json.dumps({k: report[k] for k in ('raw_elements','basin_features','counts_by_osm_type')}) , flush=True)


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--scope-manifest');parser.add_argument('--output',type=Path)
    args=parser.parse_args();main(scope_manifest=args.scope_manifest,output=args.output)
