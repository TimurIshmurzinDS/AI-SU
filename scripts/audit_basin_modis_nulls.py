"""Read-only audit of latest MODIS nulls using native categorical fill codes."""
import hashlib
import json
from collections import Counter
from pathlib import Path

import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.warp import transform as transform_xy
from pyproj import Transformer
from shapely.geometry import shape, mapping
from shapely.ops import transform

ROOT = Path(__file__).resolve().parents[1]


def main():
    et_path = ROOT / 'output/basin-coverage/geoai-20261117/modis-annual-et/manifest.json'
    snow_path = ROOT / 'output/basin-coverage/geoai-20261117/modis-snow-2024/manifest.json'
    et = json.loads(et_path.read_text(encoding='utf8'))
    snow = json.loads(snow_path.read_text(encoding='utf8'))
    zones = json.loads((ROOT / et['zones_path']).read_text(encoding='utf8'))['features']
    zones.sort(key=lambda f: str(f['properties']['HYBAS_ID']))
    project = Transformer.from_crs(4326, 6933, always_xy=True).transform
    grid_path = et_path.parent / 'modis-terra-et-pet-qc-2025-basin-500m.tif'
    with rasterio.open(grid_path) as grid:
        labels = rasterize([(mapping(transform(project, shape(f['geometry']))), i + 1)
                            for i, f in enumerate(zones)], out_shape=grid.shape,
                           transform=grid.transform, dtype='uint16')
        affine = grid.transform
    nulls = [r for r in et['records'] if r['year'] == 2025 and
             r['zone_id'] != 'ili-balkhash-full-basin' and r['mean_et_kg_m2_year'] is None]
    lookup = {str(f['properties']['HYBAS_ID']): i + 1 for i, f in enumerate(zones)}
    sources = [s for s in et['sources'] if '.A2025' in s['item_id'] and s['layer'] == 'ET_500m']
    result = []
    for row in nulls:
        zid = row['zone_id']
        rr, cc = np.where(labels == lookup[zid])
        xs, ys = rasterio.transform.xy(affine, rr, cc)
        codes = np.full(len(rr), -1, dtype='int32')
        for source in sources:
            with rasterio.open(ROOT / source['local_path']) as ds:
                xx, yy = transform_xy('EPSG:6933', ds.crs, list(xs), list(ys)) if len(rr) else ([], [])
                for i, (x, y) in enumerate(zip(xx, yy)):
                    if ds.bounds.left <= x < ds.bounds.right and ds.bounds.bottom < y <= ds.bounds.top:
                        codes[i] = int(next(ds.sample([(x, y)]))[0])
        counts = dict(sorted(Counter(map(str, codes)).items()))
        snow_counts = Counter()
        for record in snow['records']:
            if record['zone_id'] == zid:
                snow_counts.update(record['source_class_counts'])
        reason = ('NO_500M_PIXEL_CENTRE' if not len(rr) else
                  'NOT_APPLICABLE_MOD16_WATER_OR_SALT' if np.all(codes == 65534) else
                  'NOT_APPLICABLE_MOD16_WATER_AND_WETLAND' if np.all(np.isin(codes, [65531, 65534])) else
                  'MIXED_NATIVE_FILL_CODES_REVIEW_REQUIRED')
        result.append({'zone_id': zid, 'grid_pixels': len(rr), 'native_et_code_counts': counts,
                       'classification': reason, 'snow_2024_pixel_period_class_counts': dict(snow_counts),
                       'source_et_record': row})
    output = ROOT / 'output/basin-coverage/continuation-20261118/requirement-gap-audit'
    output.mkdir(parents=True, exist_ok=True)
    payload = {'method': 'Nearest native pixel at exact published EPSG:6933 500m zone grid centres; no interpolation or DWH writes',
               'native_code_meanings': {'65534': 'perennial salt or water bodies; ET not calculated',
                                        '65531': 'permanent wetlands/inundated marshland',
                                        '65533': 'barren/sparse vegetation', '65535': 'fill'},
               'guide_url': et['provider_guide_url'], 'guide_page': 26,
               'et_manifest_sha256': hashlib.sha256(et_path.read_bytes()).hexdigest(),
               'snow_manifest_sha256': hashlib.sha256(snow_path.read_bytes()).hexdigest(),
               'boundary_sha256': et['boundary_sha256'], 'zones_sha256': et['zones_sha256'],
               'sources': sources, 'null_zones': result,
               'interpretation': 'Missing land ET is not zero lake evaporation. A subpixel zone needs finer-resolution evidence, not imputation.'}
    (output / 'modis-null-classification.json').write_text(json.dumps(payload, indent=2), encoding='utf8')
    print(json.dumps({'null_zones': len(result), 'classifications': dict(Counter(r['classification'] for r in result))}))


if __name__ == '__main__':
    main()
