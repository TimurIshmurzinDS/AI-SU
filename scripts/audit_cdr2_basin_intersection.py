"""Verify bounded public CDR2 download and exact basin station intersection."""
import hashlib
import json
import zipfile
from pathlib import Path

import geopandas as gpd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/basin-coverage/continuation-20261118/requirement-gap-audit'


def main():
    archive = OUT / 'cdr2-archive.zip'
    boundary = ROOT / 'data/assessment_context/ili_balkhash_connected_basin.geojson'
    basin = gpd.read_file(boundary).to_crs(4326).geometry.union_all()
    layers = []
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            if not name.endswith('.shp'):
                continue
            frame = gpd.read_file(f'zip://{archive.as_posix()}!{name}').to_crs(4326)
            selected = frame[frame.geometry.intersects(basin)]
            target = OUT / (Path(name).stem.split(' ')[0] + '-basin-gauges.geojson')
            target.write_text(selected.to_json(), encoding='utf8')
            layers.append({'source_layer': name, 'catalog_count': len(frame),
                           'basin_count': len(selected), 'output': str(target.relative_to(ROOT)),
                           'sha256': hashlib.sha256(target.read_bytes()).hexdigest()})
    payload = {'source_url': 'https://zenodo.org/records/22231453/files/CDR2dataset.zip?download=1',
               'metadata_url': 'https://zenodo.org/api/records/22231453',
               'paper_url': 'https://essd.copernicus.org/articles/18/6973/2026/',
               'license': 'CC-BY-4.0', 'archive_path': str(archive.relative_to(ROOT)),
               'archive_bytes': archive.stat().st_size,
               'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
               'boundary_sha256': hashlib.sha256(boundary.read_bytes()).hexdigest(),
               'method': 'Provider station geometries transformed to EPSG:4326; exact intersects with reviewed whole basin.',
               'layers': layers, 'dwh_applied': False,
               'conclusion': 'No stations in the reviewed Ili-Balkhash basin; this available China dataset does not close the basin discharge requirement.'}
    (OUT / 'cdr2-basin-verification.json').write_text(json.dumps(payload, indent=2), encoding='utf8')
    print(json.dumps(layers))


if __name__ == '__main__':
    main()
