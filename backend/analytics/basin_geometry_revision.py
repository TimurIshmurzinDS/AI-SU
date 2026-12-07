"""Verified display-only topology revision; original analytical provenance survives."""
import hashlib
import json
from pathlib import Path

from shapely.geometry import shape

BASE = Path(__file__).resolve().parents[2] / 'data/assessment_context'
PROOF_FILE = 'ili-balkhash-l7-repaired-v1.proof.json'
PROOF_SHA256 = 'c9b53750fd749506cb960860f47b0c0faeef3a1caab14eaca9f926f23f56ce94'
CHANGED_IDS = frozenset({'4070247130', '4070273270'})
SERIALIZATION_PROOF = 'ili-balkhash-l7-dwh-serialization-v1.json'
SERIALIZATION_SHA256 = '9f2a5216db46b6711b1465bae49c40ecb77ae2366ebf5010eb2e4e8f939b870d'


def _load(base):
    raw = (base / PROOF_FILE).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PROOF_SHA256:
        raise ValueError('Geometry revision proof changed')
    proof = json.loads(raw)
    path = (base / proof['derivative_file']).resolve()
    if not path.is_relative_to(base.resolve()):
        raise ValueError('Invalid derivative path')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != proof['derivative_sha256']:
        raise ValueError('Geometry derivative changed')
    rows = json.loads(raw)['features']
    indexed = {str(r['properties']['HYBAS_ID']): r['geometry'] for r in rows}
    if len(rows) != 193 or len(indexed) != 193:
        raise ValueError('Invalid derivative identities')
    for key in CHANGED_IDS:
        geometry = shape(indexed[key])
        if not geometry.is_valid or hashlib.sha256(geometry.wkb).hexdigest() != proof['changed_zones'][key]['repaired_wkb_sha256']:
            raise ValueError('Invalid repaired geometry')
    raw = (base / SERIALIZATION_PROOF).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SERIALIZATION_SHA256:
        raise ValueError('Serialization review changed')
    variants = json.loads(raw)
    if variants['source_sha256'] != proof['original_zone_sha256']:
        raise ValueError('Serialization review source differs')
    proof['verified_input_hashes'] = {}
    for row in variants['records']:
        identifier = row['zone_id']
        if (row['original_wkb_sha256'] != proof['changed_zones'][identifier]['original_wkb_sha256']
            or row['source_sha256'] != proof['original_source_archive_sha256']
            or row['boundary_sha256'] != proof['boundary_sha256']):
            raise ValueError('Serialization review linkage differs')
        proof['verified_input_hashes'][identifier] = {row['original_wkb_sha256'], row['dwh_wkb_sha256']}
    if set(proof['verified_input_hashes']) != CHANGED_IDS:
        raise ValueError('Incomplete serialization review')
    return proof, indexed


def apply_geometry_revision(features, *, base=BASE):
    candidates = [f for f in features if f['properties'].get('feature_type') == 'subbasin_l7'
                  and str(f['properties'].get('source_feature_id')) in CHANGED_IDS]
    if not candidates:
        return
    try:
        proof, geometries = _load(base)
    except (OSError, ValueError, KeyError, TypeError):
        for feature in candidates:
            feature['properties']['geometry_revision'] = {'status': 'NOT_APPLIED_INVALID_PROOF'}
        return
    for feature in candidates:
        props = feature['properties']; identifier = str(props['source_feature_id'])
        try:
            original_sha = hashlib.sha256(shape(feature['geometry']).wkb).hexdigest()
            matches = (original_sha in proof['verified_input_hashes'][identifier]
                       and props.get('boundary_sha256') == proof['boundary_sha256']
                       and props.get('source_sha256') == proof['original_source_archive_sha256'])
        except (ValueError, TypeError, KeyError):
            matches = False
        if not matches:
            props['geometry_revision'] = {'status': 'NOT_APPLIED_SOURCE_MISMATCH'}
            continue
        feature['geometry'] = geometries[identifier]
        props['geometry_revision'] = {
            'status': 'APPLIED_DISPLAY_ONLY', 'version': proof['version'],
            'derivative_sha256': proof['derivative_sha256'], 'proof_sha256': PROOF_SHA256,
            'serialization_proof_sha256': SERIALIZATION_SHA256,
            'original_geometry_wkb_sha256': original_sha,
            'original_zone_sha256': proof['original_zone_sha256'],
            'analytical_context_basis': 'ORIGINAL_SOURCE_GEOMETRY_UNCHANGED',
            'impact': proof['changed_zones'][identifier],
        }
