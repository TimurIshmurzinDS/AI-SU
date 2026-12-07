"""Read-only independent proof audit of public persona raw response archives."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'output/ecodata-kazhydromet-closure-20261118/climate'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run():
    results = []
    for name in ('persona', 'persona-annual-regions', 'persona-annual-other-regions', 'persona-historical-regions'):
        folder = BASE / name
        plan_path = folder / 'request-plan.json'
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        errors, missing, verified = [], [], []
        inventory = BASE / 'inventory/app_persona.json'
        if digest(inventory) != plan['inventory_sha256']:
            errors.append({'stage': 'inventory', 'reason': 'SHA_MISMATCH'})
        ids = [r['id'] for r in plan['requests']]
        if len(set(ids)) != len(ids):
            errors.append({'stage': 'plan', 'reason': 'DUPLICATE_REQUEST_ID'})
        for request in plan['requests']:
            raw = folder / 'raw' / (request['id'] + '.json')
            proof_path = raw.with_name(raw.name + '.proof.json')
            if not raw.exists() or not proof_path.exists():
                missing.append({'request_id': request['id'], 'raw_exists': raw.exists(), 'proof_exists': proof_path.exists()})
                continue
            try:
                data = raw.read_bytes()
                proof = json.loads(proof_path.read_text(encoding='utf-8'))
                payload = json.loads(data)
                checks = {
                    'sha256': hashlib.sha256(data).hexdigest() == proof['sha256'],
                    'bytes': len(data) == proof['bytes'],
                    'source_url': proof['source_url'] == plan['source_url'] == 'http://ecodata.kz:3838/app_persona/',
                    'request': proof['request'] == request,
                    'proof_inputs': proof['requested_inputs'] == request['inputs'],
                    'raw_inputs': payload['source_inputs'] == request['inputs'],
                    'row_count': len(payload['rows']) == proof['rows'] == payload['info']['recordsDisplay'],
                    'draw_complete': payload['info']['end'] == payload['info']['recordsDisplay'],
                    'header_or_identified_empty_response': (isinstance(payload.get('header_html'), str) and '<thead' in payload['header_html']) or (not payload['rows'] and bool(payload.get('caption')) and bool(payload.get('tab_text'))),
                    'status': proof['status'] == ('RAW_ACQUIRED_NOT_NORMALIZED' if payload['rows'] else 'EMPTY_RESPONSE_NOT_ABSENCE_PROOF'),
                }
                failed = [k for k, v in checks.items() if not v]
                if failed:
                    errors.append({'request_id': request['id'], 'failed_checks': failed})
                else:
                    verified.append({'request_id': request['id'], 'path': str(raw.relative_to(ROOT)),
                                     'sha256': proof['sha256'], 'proof_sha256': digest(proof_path),
                                     'bytes': len(data), 'rows': len(payload['rows']),
                                     'header_present': bool(payload.get('header_html'))})
            except (KeyError, ValueError, TypeError) as exc:
                errors.append({'request_id': request['id'], 'error_type': type(exc).__name__})
        unexpected = sorted(p.name for p in (folder / 'raw').glob('*.json.proof.json')
                            if p.name.removesuffix('.json.proof.json') not in set(ids))
        results.append({'folder': name, 'plan_sha256': digest(plan_path), 'planned': len(ids),
                        'verified': len(verified), 'empty_responses': sum(v['rows'] == 0 for v in verified),
                        'verified_bytes': sum(v['bytes'] for v in verified), 'missing': missing,
                        'errors': errors, 'unexpected_proofs': unexpected, 'artifacts': verified})
    receipt = {'captured_at': datetime.now(timezone.utc).isoformat(), 'scope': 'RAW_ONLY_NO_DWH_WRITE',
               'status': 'PASS' if all(not x['errors'] and not x['missing'] and not x['unexpected_proofs'] for x in results) else 'INCOMPLETE_OR_FAILED',
               'empty_response_is_absence_proof': False, 'results': results}
    out = BASE / 'verification' / ('persona-raw-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f') + '.json')
    out.parent.mkdir(exist_ok=True)
    with out.open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'receipt': str(out.relative_to(ROOT)), 'status': receipt['status'],
                      'results': [{k: x[k] for k in ('folder', 'planned', 'verified', 'empty_responses', 'missing', 'errors', 'unexpected_proofs')} for x in results]}))


if __name__ == '__main__':
    run()
