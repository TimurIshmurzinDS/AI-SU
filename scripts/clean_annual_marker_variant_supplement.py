"""Recover exact plain/I ordinal headers; source summaries are not station headings."""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
import re
from pathlib import Path
import sys

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'AI-For-Energy-parser'))
sys.path.insert(0, str(ROOT))
from src.facts.adapters.annual_marker_variants import VERSION, extract_exact_header
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry, extract_page
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
from scripts.verify_archive_cleaning_inputs import checked_file, sha_file


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, default=ROOT / 'output/cleaning-20261119/annual/v3')
    parser.add_argument('--source-receipt', type=Path, default=ROOT / 'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    parser.add_argument('--scope-manifest', type=Path, default=ROOT / 'data/assessment_context/balkhash-alakol-kz-scope.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    for key in ('baseline', 'source_receipt', 'scope_manifest', 'output'):
        path = getattr(args, key).resolve()
        if not path.is_relative_to(ROOT):
            raise ValueError('Path outside workspace')
        setattr(args, key, path)
    out = args.output.resolve()
    if out.exists():
        raise FileExistsError('Immutable supplement already exists')
    manifest = json.loads((args.baseline / 'manifest.json').read_text(encoding='utf-8'))
    for proof in manifest['artifacts']:
        checked_file(ROOT, proof['path'], proof['sha256'])
    sources = json.loads(args.source_receipt.read_text(encoding='utf-8'))['records']
    if sha_file(args.source_receipt) != manifest['source_receipt']['sha256']:
        raise ValueError('Baseline and source receipt differ')
    stations, boundary, registry_proofs = reviewed_stations(ROOT, [], args.scope_manifest)
    providers = {s['station_code']: s for s in stations}
    scope = json.loads(args.scope_manifest.read_text(encoding='utf-8'))
    baseline_keys = set()
    with gzip.open(args.baseline / 'daily-candidates.jsonl.gz', 'rt', encoding='utf-8') as stream:
        for line in stream:
            row = json.loads(line)
            baseline_keys.add((row['source_sha256'], row['station_code'], row['parameter'], row['date']))
    prior = ROOT / 'output/cleaning-20261119/annual/daily-footnote-supplement-v1'
    prior_manifest = json.loads((prior / 'manifest.json').read_text(encoding='utf8'))
    for proof in prior_manifest['artifacts']:
        checked_file(ROOT, proof['path'], proof['sha256'])
    with gzip.open(prior / 'daily-candidates.jsonl.gz', 'rt', encoding='utf8') as stream:
        for line in stream:
            row=json.loads(line); baseline_keys.add((row['source_sha256'],row['station_code'],row['parameter'],row['date']))
    prior_pages={(r['source_sha256'],r['page']) for r in json.loads((prior/'page-resolution-ledger.json').read_text(encoding='utf8')) if r['status']=='RECOVERED_SOURCE_GRID'}
    definition_path=ROOT/'output/cleaning-20261119/annual/ordinal-marker-qualification-v1/published-marker-definitions.json'
    definitions=json.loads(definition_path.read_text(encoding='utf8'))
    extra_prior=ROOT/'output/cleaning-20261119/annual/daily-header-supplement-v2'
    for proof in json.loads((extra_prior/'manifest.json').read_text(encoding='utf8'))['artifacts']: checked_file(ROOT,proof['path'],proof['sha256'])
    with gzip.open(extra_prior/'daily-candidates.jsonl.gz','rt',encoding='utf8') as f:
        for line in f:
            r=json.loads(line);baseline_keys.add((r['source_sha256'],r['station_code'],r['parameter'],r['date']))
    triage_path=ROOT/'output/cleaning-20261119/annual/daily-remaining-triage-v1/remaining-pages.json'
    allowed={(r['source_sha256'],r['page']) for r in json.loads(triage_path.read_text(encoding='utf8')) if r['triage_category'] in {'GREEK_I_ENCODING_REQUIRES_EXPLICIT_GLYPH_REVIEW','POST_DOT_DIGIT_OR_MARKER_REQUIRES_NATIVE_GEOMETRY_REVIEW'}}
    quarantine = json.loads((args.baseline / 'quarantine.json').read_text(encoding='utf-8'))
    targets = defaultdict(list)
    for item in quarantine:
        if (item['source_sha256'],item['page']) not in allowed:continue
        if (item['source_sha256'],item['page']) in prior_pages: continue
        if item['reason'] in {'ORDINAL_NOT_IN_SAME_BOOK_REGISTRY', 'ORDINAL_STATION_LABEL_MISMATCH', 'ORDINAL_HEADER_AMBIGUOUS_OR_MISSING'}:
            targets[item['source_sha256']].append(item)
    candidates = defaultdict(list)
    ledger = []
    for source in sources:
        path = checked_file(ROOT, source['raw_path'], source['sha256'])
        with pymupdf.open(path) as doc:
            registry = extract_ordinal_registry(doc, source['year'], source['sha256'])
            for item in targets[source['sha256']]:
                entry = {k: item[k] for k in ('year', 'page', 'source_sha256', 'reason')}
                entry['baseline_reason'] = entry.pop('reason')
                page = doc[item['page'] - 1]
                try:
                    table_match=re.search(r'Таблица\s+(1\.[23])',page.get_text()[:300],re.I)
                    defs=[d for d in definitions if d['source_sha256']==source['sha256'] and d['source_year']==source['year'] and table_match and d['source_table']==table_match[1]]
                    definition=defs[0] if len(defs)==1 else None
                    if definition:
                        actual=doc[definition['source_page']-1].get_text()
                        if hashlib.sha256(actual.encode()).hexdigest()!=definition['native_text_sha256']: raise ValueError('MARKER_DEFINITION_PROOF_CHANGED')
                    result = extract_exact_header(page,source['year'],registry,definition)
                    if result['station_code'] not in providers:
                        raise ValueError('STATION_NOT_IN_REVIEWED_SCOPE_REGISTRY')
                    if any((source['sha256'], result['station_code'], result['parameter'], r['date']) in baseline_keys for r in result['records']):
                        raise ValueError('BASELINE_STATION_PERIOD_OVERLAP_REQUIRES_REVIEW')
                    candidates[(source['sha256'], result['station_code'], result['parameter'])].append((source, entry, result))
                except ValueError as exc:
                    ledger.append(entry | {'status': 'REMAINS_QUARANTINED', 'reason': str(exc)})
    out.mkdir(parents=True, exist_ok=False)
    counts = Counter()
    seen = set()
    with gzip.open(out / 'daily-candidates.jsonl.gz', 'wt', encoding='utf-8') as stream:
        for entries in candidates.values():
            if len(entries) != 1:
                ledger.extend(item | {'status': 'REMAINS_QUARANTINED', 'reason': 'DUPLICATE_STATION_PARAMETER_PAGES'} for _, item, _ in entries)
                continue
            source, item, result = entries[0]
            ledger.append(item | {'status': 'RECOVERED_SOURCE_GRID', 'station_code': result['station_code'],
                                 'parameter': result['parameter'], 'cells': len(result['records']),
                                 'identity_proof': result['station_identity_proof']})
            for cell in result['records']:
                key = (source['sha256'], result['station_code'], result['parameter'], cell['date'])
                if key in seen:
                    raise ValueError('Duplicate supplementary source station period')
                seen.add(key)
                identity = f"{source['sha256']}:{item['page']}:{result['station_code']}:{result['parameter']}:{cell['date']}"
                record = cell | {
                    'candidate_id': 'annual_' + hashlib.sha256(identity.encode()).hexdigest(),
                    'station_code': result['station_code'], 'canonical_entity_id': providers[result['station_code']]['canonical_entity_id'],
                    'parameter': result['parameter'], 'unit': result['unit'],
                    'source_year': source['year'], 'source_page': item['page'], 'source_table': result['table'],
                    'source_sha256': source['sha256'], 'source_url': source['url'], 'source_asset_id': source['asset_id'],
                    'header_text': result['header_text'], 'temporal_basis': result['temporal_basis'], 'datum_basis': result['datum_basis'],
                    'station_identity_basis': 'SAME_PDF_EXPLICIT_ORDINAL_RAISED_MARKER_AND_EXACT_LABEL',
                    'station_identity_proof': result['station_identity_proof'], 'extractor_version': VERSION,
                    'scope_id': scope['scope_id'], 'boundary_sha256': boundary, 'dwh_eligible': False,
                    'review_gate': 'SOURCE_FOOTNOTE_METHOD_AND_CROSS_ARCHIVE_CONFLICT_REVIEW_REQUIRED'}
                stream.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
                counts['records'] += 1
                counts['parameter:' + result['parameter']] += 1
                counts['status:' + cell['status']] += 1
    write(out / 'page-resolution-ledger.json', ledger)
    artifacts = [{'path': p.relative_to(ROOT).as_posix(), 'sha256': sha_file(p), 'bytes': p.stat().st_size} for p in sorted(out.iterdir())]
    dependencies = [Path(__file__), ROOT / 'AI-For-Energy-parser/src/facts/adapters/annual_marker_variants.py', ROOT / 'AI-For-Energy-parser/src/facts/adapters/kazhydromet_annual_daily.py']
    write(out / 'manifest.json', {
        'status': 'REVIEW_GATED_ADDITIONAL_SOURCE_GRIDS_NO_DWH_WRITE', 'version': VERSION,
        'baseline_manifest': {'path': (args.baseline / 'manifest.json').relative_to(ROOT).as_posix(), 'sha256': sha_file(args.baseline / 'manifest.json')},
        'extra_prior_manifest': {'path':(extra_prior/'manifest.json').relative_to(ROOT).as_posix(),'sha256':sha_file(extra_prior/'manifest.json')},
        'bounded_target_proof': {'path':triage_path.relative_to(ROOT).as_posix(),'sha256':sha_file(triage_path)},
        'visual_marker_proof': {'path':'output/cleaning-20261119/annual/review/remaining-20-marker-headers.png','sha256':sha_file(ROOT/'output/cleaning-20261119/annual/review/remaining-20-marker-headers.png')},
        'prior_supplement_manifest': {'path': (prior/'manifest.json').relative_to(ROOT).as_posix(), 'sha256': sha_file(prior/'manifest.json')},
        'marker_definition_proof': {'path': definition_path.relative_to(ROOT).as_posix(), 'sha256': sha_file(definition_path)},
        'source_receipt': {'path': args.source_receipt.relative_to(ROOT).as_posix(), 'sha256': sha_file(args.source_receipt)},
        'scope_id': scope['scope_id'], 'boundary_sha256': boundary, 'registry_proofs': registry_proofs,
        'counts': dict(counts), 'page_status_counts': dict(Counter(x['status'] for x in ledger)),
        'source_books_scanned': len(sources), 'baseline_source_period_overlap': 0,
        'artifacts': artifacts, 'code_proofs': [{'path': p.relative_to(ROOT).as_posix(), 'sha256': sha_file(p)} for p in dependencies],
        'limitations': ['Only20 reviewed target pages; raised digit or Greek-I encoding retained, source-specific legend and exact label required.',
                        'Exact source labels only; no station alias or site epoch merge.',
                        'Only previously quarantined pages considered; baseline never modified.',
                        'Remaining unsupported pages stay quarantined; data is not DWH/KG loaded.']})
    print(json.dumps({'counts': dict(counts), 'pages': dict(Counter(x['status'] for x in ledger))}))


if __name__ == '__main__':
    main()
