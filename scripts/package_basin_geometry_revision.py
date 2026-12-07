"""Publish a new package with the checked topology-valid display derivative.

Original layers and their statistical geometry basis are retained unchanged.
"""
from pathlib import Path
import json
import sqlite3
import sys
import geopandas as gpd
from shapely.geometry import MultiPolygon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.ingest_basin_geoai_context import digest


def main():
    base = ROOT / 'output/basin-coverage/continuation-20261118'
    folder = base / 'geometry-repair-v1'
    read = lambda p: json.loads(p.read_text(encoding='utf8'))
    manifest = read(folder / 'manifest.json')
    original_proof = manifest['point_reference_package']
    original = ROOT / original_proof['path']
    derivative_proof = manifest['repaired_geometry']
    derivative = ROOT / derivative_proof['path']
    for path, proof in ((original, original_proof), (derivative, derivative_proof)):
        if digest(path) != proof['sha256']:
            raise ValueError('Input changed after geometry audit')
    expected = gpd.read_file(derivative)
    if len(expected) != 193 or not expected.HYBAS_ID.is_unique or not expected.is_valid.all():
        raise ValueError('Invalid revised geometry inventory')
    target = folder / 'ili-balkhash-water-energy.topology-v1.gpkg'
    layer = 'subbasins_l7_repaired_v1'
    if not target.exists():
        with sqlite3.connect(original.as_uri()+'?mode=ro', uri=True) as source:
            with sqlite3.connect(target) as destination:
                source.backup(destination)
        expected.to_file(target, layer=layer, driver='GPKG')
    actual = gpd.read_file(target, layer=layer).set_index('HYBAS_ID')
    expected = expected.set_index('HYBAS_ID')
    if actual.crs != expected.crs or set(actual.index) != set(expected.index):
        raise ValueError('Revised layer identity differs')
    # GeoPackage promotes Polygon rows in a mixed layer to MultiPolygon.
    # Compare coordinates exactly after that lossless container conversion.
    def multi(g):
        return MultiPolygon([g]) if g.geom_type == 'Polygon' else g
    if not actual.is_valid.all() or any(not multi(actual.loc[k].geometry).equals_exact(multi(expected.loc[k].geometry), 0) for k in expected.index):
        raise ValueError('Revised geometry readback differs')
    with sqlite3.connect(original.as_uri()+'?mode=ro', uri=True) as source:
        with sqlite3.connect(target.as_uri()+'?mode=ro', uri=True) as revised:
            if revised.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Invalid revised package')
            names = [r[0] for r in source.execute('SELECT table_name FROM gpkg_contents')]
            if len(list(revised.execute('SELECT table_name FROM gpkg_contents'))) != len(names)+1:
                raise ValueError('Unexpected revised layer inventory')
            for name in names:
                # Names come from the trusted prior package, not user SQL input.
                query = 'SELECT * FROM "'+name.replace('"', '""')+'" ORDER BY fid'
                if source.execute(query).fetchall() != revised.execute(query).fetchall():
                    raise ValueError('Original layer changed: '+name)
    result = {'status':'VERIFIED', 'geopackage':{'path':target.relative_to(ROOT).as_posix(), 'sha256':digest(target)},
              'source_package':original_proof, 'geometry_derivative':derivative_proof,
              'original_layers_exactly_preserved':names, 'added_layer':layer, 'valid_polygons':193,
              'semantics':'Display derivative only. Original L7 and coverage layers retain the geometry basis of existing statistics. Polygon rows are losslessly promoted to MultiPolygon in the new mixed layer; coordinates verified exactly.'}
    (folder/'package-verification.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
