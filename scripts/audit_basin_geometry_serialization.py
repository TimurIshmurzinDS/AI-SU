"""Read-only, bounded review of DWH float serialization against original L7 coordinates."""
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
from shapely.geometry import shape
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.analytics.service import engine


def main():
    source = ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    originals = {str(f['properties']['HYBAS_ID']):f['geometry'] for f in json.loads(source.read_text())['features']}
    rows = []; db = engine()
    try:
        with db.connect() as connection:
            records = connection.execute(text("SELECT source_feature_id,source_sha256,boundary_sha256,geometry FROM reviewed_basin_reference_feature WHERE feature_type='subbasin_l7' AND source_feature_id IN ('4070247130','4070273270')")).mappings()
            for record in records:
                identifier = record['source_feature_id']; original = originals[identifier]
                actual = json.loads(record['geometry']) if isinstance(record['geometry'],str) else record['geometry']
                a,b = np.asarray(original['coordinates']),np.asarray(actual['coordinates'])
                if original['type'] != actual['type'] or a.shape != b.shape:
                    raise ValueError('Geometry structure differs')
                delta = float(np.abs(a-b).max())
                if delta > 1e-12:
                    raise ValueError('Geometry differs beyond reviewed serialization precision')
                rows.append({'zone_id':identifier,'source_sha256':record['source_sha256'],
                    'boundary_sha256':record['boundary_sha256'],'coordinate_shape':list(a.shape),
                    'max_coordinate_delta_degrees':delta,
                    'original_wkb_sha256':hashlib.sha256(shape(original).wkb).hexdigest(),
                    'dwh_wkb_sha256':hashlib.sha256(shape(actual).wkb).hexdigest()})
    finally:
        db.dispose()
    if len(rows)!=2:raise ValueError('Missing or duplicate DWH identities')
    result={'status':'VERIFIED_SERIALIZATION_VARIANTS','source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'semantics':'Every coordinate compared in original order. Runtime accepts only exact reviewed WKB hashes, never a numeric tolerance.',
            'records':sorted(rows,key=lambda r:r['zone_id'])}
    target=ROOT/'data/assessment_context/ili-balkhash-l7-dwh-serialization-v1.json'
    data=json.dumps(result,indent=2)
    if target.exists() and target.read_text(encoding='utf8')!=data:raise ValueError('Prior audit differs; create a new review version')
    if not target.exists():target.write_text(data,encoding='utf8')
    print(json.dumps({'status':result['status'],'proof_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'records':result['records']}))


if __name__=='__main__':main()
