"""Source-edition-specific condition annotations; preserve unknown numeric values."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.verify_archive_cleaning_inputs import sha_file

DEFINITIONS = {'нб': 'отсутствие стока воды', 'прмз': 'промерзание', 'прсх': 'пересыхание'}


def classify(raw, definitions):
    token = ' '.join(raw.split()).casefold()
    if token in definitions and token != '-':
        return {'status': 'SOURCE_CONDITION_WITH_PUBLISHED_DEFINITION', 'condition_code': token,
                'definition': definitions[token], 'value_numeric': None}
    if '-' in definitions and re.fullmatch(r'[-–—]\s*[^\d.,/]*', token):
        return {'status': 'SOURCE_MISSING_WITH_UNINTERPRETED_MARKERS', 'condition_code': '-',
                'definition': definitions['-'], 'remaining_marker': token[1:].strip(), 'value_numeric': None}
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.input = args.input.resolve()
    args.output = args.output.resolve()
    if not args.input.is_relative_to(ROOT) or not args.output.is_relative_to(ROOT):
        raise ValueError('Input and output must stay within project')
    args.output.mkdir(parents=True, exist_ok=False)
    receipt_path = ROOT / 'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json'
    sources = json.loads(receipt_path.read_text(encoding='utf-8'))['records']
    books = {}
    for source in sources:
        if sha_file(ROOT / source['raw_path']) != source['sha256']:
            raise ValueError('Source edition SHA mismatch')
        definitions = {}
        with pymupdf.open(ROOT / source['raw_path']) as book:
            for index in range(min(14, len(book))):
                text = book[index].get_text()
                normalized = ' '.join(text.split()).casefold()
                found = {}
                for code, meaning in DEFINITIONS.items():
                    if re.search(r'(?<!\w)' + code + r'\s*[-–—]\s*' + re.escape(meaning) + r'(?!\w)', normalized):
                        found[code] = meaning
                if re.search(r'знак тире\s*\(-\)\s*[-–—]\s*указывает на отсутствие сведений', normalized):
                    found['-'] = 'отсутствие сведений'
                if found:
                    page_path = args.output / f"legend-{source['year']}-{index+1}.txt"
                    page_path.write_text(text, encoding='utf-8')
                    for code, meaning in found.items():
                        definitions[code] = {'meaning': meaning, 'page': index + 1,
                                             'text_path': page_path.relative_to(ROOT).as_posix(), 'text_sha256': sha_file(page_path)}
        books[source['sha256']] = {'year': source['year'], 'definitions': definitions}
    counts = Counter()
    output_path = args.output / 'source-condition-annotations.jsonl'
    with gzip.open(args.input, 'rt', encoding='utf-8') as stream, output_path.open('x', encoding='utf-8') as output:
        for line in stream:
            row = json.loads(line)
            annotation = classify(row['raw_value'], books[row['source_sha256']]['definitions'])
            if annotation is None:
                continue
            if row['value'] is not None:
                raise ValueError('Condition annotation would overwrite numeric source value')
            output.write(json.dumps({'candidate_id': row['candidate_id'], 'source_sha256': row['source_sha256'],
                                     'source_page': row['source_page'], 'date': row['date'], 'station_code': row['station_code'],
                                     'parameter': row['parameter'], 'original_status': row['status'], 'raw_value': row['raw_value'],
                                     **annotation}, ensure_ascii=False, sort_keys=True) + '\n')
            counts[annotation['status']] += 1
            counts['code_' + annotation['condition_code']] += 1
    (args.output / 'edition-definitions.json').write_text(json.dumps(books, ensure_ascii=False, indent=2), encoding='utf-8')
    artifacts = [{'path': path.relative_to(ROOT).as_posix(), 'sha256': sha_file(path)} for path in sorted(args.output.iterdir())]
    manifest = {'status': 'SOURCE_SYMBOL_ANNOTATIONS_NOT_NUMERIC_REPLACEMENTS', 'input_sha256': sha_file(args.input),
                'input_path': args.input.relative_to(ROOT).as_posix(), 'counts': dict(counts), 'source_editions': len(books),
                'editions_with_definitions': sum(bool(book['definitions']) for book in books.values()),
                'artifacts': artifacts, 'dwh_written': False,
                'limitations': ['Only an exact same-edition published definition authorizes a condition label.',
                                'No-flow, freezing and drying are source conditions; no measured numeric zero is invented.',
                                'Additional graphical markers retain uninterpreted raw text. Original candidates are unchanged.']}
    (args.output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: manifest[key] for key in ('status', 'counts', 'editions_with_definitions')}, ensure_ascii=True))


if __name__ == '__main__':
    main()
