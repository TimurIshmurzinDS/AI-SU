"""Publish an immutable, separately identified L7 topology repair and impact proof."""
import argparse
import hashlib
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
import shapely
from shapely.validation import explain_validity

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
OUT = ROOT / 'output/basin-coverage/continuation-20261118/geometry-repair-v1'
EXPECTED_INVALID = {4070247130, 4070273270}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def repair_polygon(geometry):
    if geometry.is_valid:
        return geometry
    fixed = shapely.make_valid(geometry, method='linework')
    if fixed.geom_type not in ('Polygon', 'MultiPolygon') or fixed.is_empty or not fixed.is_valid:
        raise ValueError('Repair did not produce a valid polygon; no components discarded')
    return fixed


def write_immutable(path, text):
    data = text.encode('utf8')
    if path.exists() and path.read_text(encoding='utf8') != text:
        raise ValueError(f'Existing version differs: {path}; use a new version directory')
    if not path.exists():
        path.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUT)
    args = parser.parse_args()
    source_sha = digest(args.source)
    original = gpd.read_file(args.source)
    if len(original) != 193 or not original.HYBAS_ID.is_unique:
        raise ValueError('Expected exactly 193 unique L7 zones')
    invalid = set(original.loc[~original.is_valid, 'HYBAS_ID'])
    if invalid != EXPECTED_INVALID:
        raise ValueError(f'Unexpected source geometry defects: {invalid}')
    fixed = original.copy()
    for idx in original.index:
        fixed.at[idx, 'geometry'] = repair_polygon(original.at[idx, 'geometry'])
    assert fixed.is_valid.all()
    unchanged = [idx for idx in original.index if original.at[idx, 'HYBAS_ID'] not in invalid]
    assert all(original.at[idx, 'geometry'].wkb == fixed.at[idx, 'geometry'].wkb for idx in unchanged)
    assert original.drop(columns='geometry').equals(fixed.drop(columns='geometry'))
    old_projected, new_projected = original.to_crs(6933), fixed.to_crs(6933)
    grid = ROOT / 'output/basin-coverage/continuation-20261118/hls-gapfill/mndwi-basin-300m.tif'
    with rasterio.open(grid) as src:
        shape, transform, crs = src.shape, src.transform, src.crs
    if crs.to_epsg() != 6933:
        raise ValueError('Unexpected reference grid CRS')
    changes = []
    for idx in original.index:
        identifier = int(original.at[idx, 'HYBAS_ID'])
        if identifier not in invalid:
            continue
        old, new = original.at[idx, 'geometry'], fixed.at[idx, 'geometry']
        old_m, new_m = old_projected.at[idx, 'geometry'], new_projected.at[idx, 'geometry']
        a = rasterize([(old_m, 1)], out_shape=shape, transform=transform, dtype='uint8')
        b = rasterize([(new_m, 1)], out_shape=shape, transform=transform, dtype='uint8')
        changes.append({'zone_id': str(identifier), 'original_diagnostic': explain_validity(old),
                        'original_wkb_sha256': hashlib.sha256(old.wkb).hexdigest(),
                        'repaired_wkb_sha256': hashlib.sha256(new.wkb).hexdigest(),
                        'original_area_m2_epsg6933': old_m.area, 'repaired_area_m2_epsg6933': new_m.area,
                        'area_delta_m2': new_m.area-old_m.area,
                        'hausdorff_distance_degrees': old.hausdorff_distance(new),
                        'bounds_unchanged': old.bounds == new.bounds,
                        'original_geometry_type': old.geom_type, 'repaired_geometry_type': new.geom_type,
                        'raster_300m_changed_cells': int(np.count_nonzero(a != b))})
    if any(c['raster_300m_changed_cells'] or c['hausdorff_distance_degrees'] != 0 or
           abs(c['area_delta_m2']) > 0.01 for c in changes):
        raise ValueError('Non-negligible geometry impact requires separate review')
    package = ROOT / 'output/basin-coverage/continuation-20261118/ili-balkhash-water-energy.gpkg'
    point_checks = {}
    for layer in ('canonical_hpp', 'kazhydromet_hydro_stations', 'kazhydromet_meteo_stations'):
        points = gpd.read_file(package, layer=layer).to_crs(original.crs)
        changed = sum(int(np.count_nonzero(points.geometry.intersects(original.at[idx, 'geometry']).values !=
                                          points.geometry.intersects(fixed.at[idx, 'geometry']).values))
                      for idx in original.index)
        point_checks[layer] = {'points': len(points), 'zone_memberships_changed': changed}
        if changed:
            raise ValueError('Point membership changed')
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / 'ili-balkhash-connected-subbasins-l7.repaired-v1.geojson'
    write_immutable(target, fixed.to_json(drop_id=True, ensure_ascii=False))
    reread = gpd.read_file(target)
    assert reread.is_valid.all() and len(reread) == 193
    assert all(a.equals_exact(b, 0) for a, b in zip(fixed.geometry, reread.geometry))
    if digest(args.source) != source_sha:
        raise ValueError('Original source changed during repair')
    proof = lambda p: {'path': p.relative_to(ROOT).as_posix(), 'sha256': digest(p)}
    manifest = {'status': 'VERIFIED_DERIVATIVE', 'version': 'l7-topology-repair-v1',
                'method': 'shapely.make_valid(method=linework); no buffering, snapping, or component dropping',
                'shapely_version': shapely.__version__, 'geos_version': shapely.geos_version_string,
                'source': proof(args.source), 'repaired_geometry': proof(target),
                'reference_raster_grid': proof(grid), 'point_reference_package': proof(package),
                'zone_count': 193, 'valid_zone_count': 193, 'unchanged_wkb_zone_count': len(unchanged),
                'properties_unchanged': True, 'changes': changes, 'point_membership_checks': point_checks,
                'integration': {'recommended_map_geometry': target.relative_to(ROOT).as_posix(),
                    'recommended_package_layer': 'subbasins_l7_repaired_v1',
                    'join_key': 'HYBAS_ID', 'replace_baseline': False,
                    'existing_context_provenance': 'Retain original zone and basin SHA on every previously computed context record. Display geometry has its own derivative SHA; do not relabel old context as computed on the derivative.',
                    'context_equivalence_scope': 'Exact equality demonstrated for the 300m EPSG:6933 HLS grid and listed point inventories only; no claim of all-resolution/all-source equivalence.'}}
    write_immutable(args.output / 'manifest.json', json.dumps(manifest, indent=2, allow_nan=False))
    # Docker copies assessment_context; the source and historical context remain untouched.
    production = ROOT / 'data/assessment_context'
    display = production / 'ili-balkhash-l7-repaired-v1.geojson'
    write_immutable(display, target.read_text(encoding='utf8'))
    reference = json.loads((production / 'ili-balkhash-full-reference.json').read_text(encoding='utf8'))
    artifact = next(a for a in reference['artifacts'] if a['source_name'] == 'HydroBASINS' and a['level'] == 7)
    display_proof = {'version': manifest['version'], 'boundary_sha256': reference['boundary_sha256'],
                     'original_zone_sha256': source_sha,
                     'original_source_archive_sha256': artifact['source_sha256'],
                     'derivative_file': display.name, 'derivative_sha256': digest(display),
                     'audit_manifest': manifest, 'changed_zones': {c['zone_id']: c for c in changes}}
    write_immutable(production / 'ili-balkhash-l7-repaired-v1.proof.json', json.dumps(display_proof, indent=2))
    print(json.dumps({'status': manifest['status'], 'source_sha256': source_sha,
                      'repaired_sha256': digest(target), 'changes': changes, 'point_membership_checks': point_checks}))


if __name__ == '__main__':
    main()
