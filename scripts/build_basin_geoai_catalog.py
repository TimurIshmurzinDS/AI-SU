"""Archive full-basin STAC metadata; never represent footprints as pixel observations."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse, urlencode

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from pyproj import Transformer
from shapely.geometry import shape, GeometryCollection
from shapely.ops import transform, unary_union

ROOT = Path(__file__).resolve().parents[1]
AREA = Transformer.from_crs(4326, 6933, always_xy=True).transform
ENDPOINT = 'https://earth-search.aws.element84.com/v1/search'


def save(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.partial')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def select_items(items, basin):
    selected = {}
    for item in items:
        geometry = shape(item['geometry'])
        if not geometry.is_valid:
            geometry = geometry.buffer(0)
        if not geometry.is_empty and geometry.intersection(basin).area > 0:
            selected[(item['collection'], item['id'])] = item
    return list(selected.values())


def footprint_coverage(items, basin, zones):
    pieces = []
    for item in items:
        geom = shape(item['geometry'])
        if not geom.is_valid:
            geom = geom.buffer(0)
        pieces.append(geom.intersection(basin))
    union = unary_union(pieces) if pieces else GeometryCollection()
    projected = transform(AREA, union)
    def fraction(geometry):
        area = transform(AREA, geometry)
        return min(1., max(0., projected.intersection(area).area / area.area)) if area.area else None
    return {'basin_footprint_fraction': fraction(basin),
            'zones': [{'zone_id': key, 'footprint_fraction': fraction(geometry)} for key, geometry in zones],
            'valid_pixel_coverage': None, 'downloaded_imagery': False,
            'semantics': 'CATALOG_FOOTPRINT_ONLY_NOT_CLOUD_FREE_OR_OBSERVED_PIXEL_COVERAGE'}


def acquire(collection, bbox, period, folder, session=None):
    session = session or requests.Session()
    session.mount('https://', HTTPAdapter(max_retries=Retry(total=4, backoff_factor=2,
                  status_forcelist=[429, 500, 502, 503, 504], allowed_methods=['GET', 'POST'])))
    query = {'collections': collection, 'bbox': ','.join(map(str, bbox)), 'datetime': period, 'limit': 100}
    url, method, body = ENDPOINT + '?' + urlencode(query), 'GET', None
    features, pages, seen = [], [], set()
    expected_total = None
    for number in range(1000):
        signature = json.dumps([url, method, body], sort_keys=True)
        if signature in seen:
            raise ValueError('STAC pagination loop')
        seen.add(signature)
        if urlparse(url).scheme != 'https' or urlparse(url).netloc != urlparse(ENDPOINT).netloc:
            raise ValueError('Unexpected STAC pagination endpoint')
        response = session.request(method, url, json=body if method == 'POST' else None, timeout=(15, 120))
        response.raise_for_status()
        payload = response.json()
        if 'features' not in payload:
            raise ValueError('STAC response missing features')
        if number == 0:
            expected_total = payload.get('numberMatched', payload.get('context', {}).get('matched'))
        path = folder / f'page-{number:04d}.json'
        save(path, payload)
        pages.append({'path': path.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        features.extend(payload['features'])
        print(json.dumps({'collection': collection, 'page': number, 'items_received': len(features)}), flush=True)
        following = next((link for link in payload.get('links', []) if link.get('rel') == 'next'), None)
        if following is None:
            if isinstance(expected_total, int) and len({(f['collection'],f['id']) for f in features}) != expected_total:
                raise ValueError('STAC incomplete result count despite end of pagination')
            return features, pages
        url = following['href']
        method = following.get('method', 'GET').upper()
        body = ({**query, **following.get('body', {})} if following.get('merge') else following.get('body')) if method == 'POST' else None
    raise ValueError('Catalog exceeded 1000 pages; incomplete results not published')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--collections', default='sentinel-2-l2a,landsat-c2-l2')
    parser.add_argument('--period', default='2024-06-01T00:00:00Z/2024-09-30T23:59:59Z')
    args = parser.parse_args()
    directory = ROOT / 'output/basin-coverage/geoai-20261117/catalogs'
    boundary_path = ROOT / 'data/assessment_context/ili_balkhash_connected_basin.geojson'
    boundary_sha = hashlib.sha256(boundary_path.read_bytes()).hexdigest()
    scope = json.loads((ROOT / 'data/assessment_context/ili-balkhash-full-scope.json').read_bytes())
    if boundary_sha != scope['boundary']['sha256']:
        raise ValueError('Reviewed boundary checksum mismatch')
    basin = shape(json.loads(boundary_path.read_bytes())['features'][0]['geometry'])
    zone_path = ROOT / 'output/basin-coverage/hydrobasins-l7-full-connected.geojson'
    zones = [(str(f['properties']['HYBAS_ID']), shape(f['geometry'])) for f in json.loads(zone_path.read_bytes())['features']]
    if len(zones) != 193 or unary_union([g for _, g in zones]).symmetric_difference(basin).area / basin.area > 1e-10:
        raise ValueError('Full193 zone coverage mismatch')
    results = []
    for collection in args.collections.split(','):
        if collection not in {'sentinel-2-l2a', 'landsat-c2-l2', 'sentinel-1-grd'}:
            raise ValueError('Unsupported collection')
        raw, pages = acquire(collection, basin.bounds, args.period, directory / collection)
        selected = select_items(raw, basin)
        geojson = directory / collection / 'basin-items.geojson'
        save(geojson, {'type': 'FeatureCollection', 'features': selected})
        result = {'collection': collection, 'period': args.period,
                  'retrieved_at_utc': datetime.now(timezone.utc).isoformat(),
                  'source': ENDPOINT, 'boundary_sha256': boundary_sha,
                  'complete_pagination': True, 'bbox_items_received': len(raw),
                  'basin_unique_items': len(selected), 'pages': pages,
                  'items_path': geojson.relative_to(ROOT).as_posix(),
                  'items_sha256': hashlib.sha256(geojson.read_bytes()).hexdigest(),
                  **footprint_coverage(selected, basin, zones)}
        save(directory / collection / 'manifest.json', result)
        results.append(result)
    save(directory / 'manifest.json', {'schema_version': 'basin-geoai-catalog-v1', 'collections': results})
    print(json.dumps({'status': 'CATALOGS_ARCHIVED_NOT_IMAGERY', 'collections': [{k: r[k] for k in ('collection', 'basin_unique_items', 'basin_footprint_fraction')} for r in results]}), flush=True)


if __name__ == '__main__':
    main()
