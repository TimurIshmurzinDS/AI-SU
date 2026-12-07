"""Exact native-cell polygon overlaps for the zone absent from 500m centre sampling."""
import json
import math
from pathlib import Path
from collections import defaultdict

import rasterio
from rasterio.windows import Window
from pyproj import Transformer
from shapely.geometry import shape, box
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]


def main():
    base = ROOT / 'output/basin-coverage/geoai-20261117'
    et = json.loads((base / 'modis-annual-et/manifest.json').read_text(encoding='utf8'))
    snow = json.loads((base / 'modis-snow-2024/manifest.json').read_text(encoding='utf8'))
    features = json.loads((ROOT / et['zones_path']).read_text(encoding='utf8'))['features']
    zone = shape(next(f['geometry'] for f in features if str(f['properties']['HYBAS_ID']) == '4070223160'))
    area = transform(Transformer.from_crs(4326, 6933, always_xy=True).transform, zone).area
    records = []
    sources = [s for s in et['sources'] if '.A2025' in s['item_id'] and s['layer'] == 'ET_500m'] + [s for s in snow['sources'] if s['layer'] == 'Maximum_Snow_Extent']
    for s in sources:
        with rasterio.open(ROOT / s['local_path']) as ds:
            native_zone = transform(Transformer.from_crs(4326, ds.crs, always_xy=True).transform, zone)
            if not native_zone.intersects(box(*ds.bounds)):
                continue
            window = rasterio.windows.from_bounds(*native_zone.bounds, ds.transform)
            r0, c0 = max(0, math.floor(window.row_off)), max(0, math.floor(window.col_off))
            r1 = min(ds.height, math.ceil(window.row_off + window.height))
            c1 = min(ds.width, math.ceil(window.col_off + window.width))
            data = ds.read(1, window=Window(c0, r0, c1-c0, r1-r0))
            to_area = Transformer.from_crs(ds.crs, 6933, always_xy=True).transform
            areas = defaultdict(float)
            cells = []
            for r in range(r0, r1):
                for c in range(c0, c1):
                    x0, y0 = ds.transform * (c, r)
                    x1, y1 = ds.transform * (c+1, r+1)
                    intersection = native_zone.intersection(box(x0, y1, x1, y0))
                    if intersection.is_empty or intersection.area <= 0:
                        continue
                    overlap = transform(to_area, intersection).area
                    code = int(data[r-r0, c-c0])
                    areas[str(code)] += overlap
                    cells.append({'row': r, 'col': c, 'code': code, 'overlap_m2': overlap})
            records.append({'item_id': s['item_id'], 'source_url': s['source_url'],
                            'source_path': s['local_path'], 'source_sha256': s['sha256'],
                            'class_overlap_m2': dict(areas), 'cells': cells})
    out = ROOT / 'output/basin-coverage/continuation-20261118/requirement-gap-audit/subpixel-native-overlap.json'
    out.write_text(json.dumps({'zone_id': '4070223160', 'zone_area_m2_epsg6933': area,
        'boundary_sha256': et['boundary_sha256'], 'zones_sha256': et['zones_sha256'],
        'method': 'Exact polygon intersection in native sinusoidal CRS, overlap transformed to EPSG:6933 for area. No nearest-point extrapolation.',
        'dwh_applied': False, 'records': records}, indent=2), encoding='utf8')
    print(json.dumps({'zone_area_m2': area, 'records': len(records),
                      'class_sets': sorted(set(tuple(sorted(r['class_overlap_m2'])) for r in records))}))


if __name__ == '__main__':
    main()
