"""Audit a selected immutable staging set without adding unlike observation grains."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def within(root, path):
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError('Path escapes workspace: ' + str(path))
    return resolved


def verify_set(root, manifests):
    root = Path(root).resolve()
    artifacts = {}
    datasets = []
    count_keys = {'records', 'candidate_records', 'source_rows', 'station_count',
                  'stations', 'books', 'book_count', 'physical_observations',
                  'record_counts', 'counts', 'cell_counts', 'raw_rows',
                  'clean_rows', 'quarantine_rows', 'duplicate_rows',
                  'whole_waterbody_canonical_records', 'sector_parent_links', 'unresolved',
                  'totals', 'candidate_count', 'reviewed_cells', 'reviewed_rows'}
    for item in manifests:
        manifest_path = within(root, root / item)
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        proofs = manifest.get('artifacts', [])
        if not proofs and 'artifact' in manifest:
            proofs = [manifest['artifact']]
        if not proofs:
            raise ValueError('Manifest has no artifacts: ' + str(item))
        for proof in proofs:
            if 'path' in proof:
                path = within(root, root / proof['path'])
            else:
                path = within(root, manifest_path.parent / proof['name'])
            key = path.relative_to(root).as_posix()
            expected = proof['sha256']
            if key in artifacts:
                if expected != artifacts[key]['sha256']:
                    raise ValueError('Conflicting artifact proofs: ' + key)
                continue
            actual = digest(path)
            if actual != expected:
                raise ValueError('SHA mismatch: ' + key)
            size = path.stat().st_size
            if 'bytes' in proof and size != proof['bytes']:
                raise ValueError('Size mismatch: ' + key)
            artifacts[key] = {'path': key, 'sha256': actual, 'bytes': size}
        datasets.append({'manifest': manifest_path.relative_to(root).as_posix(),
                         'manifest_sha256': digest(manifest_path),
                         'source_status': manifest.get('status'),
                         'declared_counts': {key: manifest[key] for key in sorted(count_keys & manifest.keys())},
                         'artifact_references_verified': len(proofs)})
    return {'status': 'SELECTED_STAGING_ARTIFACT_SHA_VERIFIED',
            'captured_at': datetime.now(timezone.utc).isoformat(),
            'datasets': datasets, 'unique_artifacts': len(artifacts),
            'unique_artifact_bytes': sum(a['bytes'] for a in artifacts.values()),
            'artifacts': list(artifacts.values()), 'dwh_or_graph_writes': False,
            'limitations': ['This is an integrity audit, not source semantics or load approval.',
                            'Counts remain per dataset: daily, spot, monthly, sector and nominal-slot records must not be added as equivalent observations.',
                            'Byte size covers selected artifact references only, not all raw archives, databases, intermediate runs or the whole project.',
                            'Persona acquisition freshness corrections and remaining source coverage are tracked separately.']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', action='append', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = within(ROOT, ROOT / args.output)
    if output.exists():
        raise FileExistsError('Immutable audit already exists')
    result = verify_set(ROOT, args.manifest)
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({key: result[key] for key in ('status', 'unique_artifacts', 'unique_artifact_bytes')}))


if __name__ == '__main__':
    main()
