import json
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'AI-For-Energy-parser'))
from src.facts.adapters.annual_ordinal_footnotes import ordinal_aliases
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry, extract_page


def source_page():
    receipt = json.loads((ROOT / 'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json').read_text(encoding='utf-8'))
    source = next(s for s in receipt['records'] if s['year'] == 2001)
    doc = pymupdf.open(ROOT / source['raw_path'])
    return doc, extract_ordinal_registry(doc, 2001, source['sha256'])


def test_native_superscript_is_not_part_of_station_ordinal():
    doc, registry = source_page()
    with doc:
        aliases = ordinal_aliases(doc[30].get_text('dict'), 2001, registry)
        assert list(aliases) == ['71']
        assert aliases['71']['ordinal'] == '7'
        assert aliases['71']['station_code'] == '14187'
        assert aliases['71']['typographic_ordinal_proof']['source_marker'] == '1'
        grid = extract_page(doc[30], 2001, ordinal_registry=registry | aliases)
        assert grid['station_code'] == '14187'
        assert grid['records'][0]['value'] == 72
        assert len(grid['records']) == 365


def test_same_baseline_digits_or_unflagged_small_digit_are_not_stripped():
    doc, registry = source_page()
    with doc:
        data = doc[30].get_text('dict')
        spans = next(line['spans'] for block in data['blocks'] for line in block.get('lines', [])
                     if [span['text'] for span in line['spans']][:2] == ['7', '1'])
        spans[1]['origin'] = (spans[1]['origin'][0], spans[0]['origin'][1])
        assert not ordinal_aliases(data, 2001, registry)
        spans[1]['origin'] = (spans[1]['origin'][0], spans[0]['origin'][1] - 5)
        spans[1]['flags'] &= ~1
        assert not ordinal_aliases(data, 2001, registry)


def test_wrong_label_year_or_existing_ordinal_never_overridden():
    doc, registry = source_page()
    with doc:
        page = doc[30].get_text('dict')
        assert not ordinal_aliases(page, 2002, registry)
        changed = registry | {'7': registry['7'] | {'station_label': 'Different station'}}
        assert not ordinal_aliases(page, 2001, changed)
        assert not ordinal_aliases(page, 2001, registry | {'71': registry['7']})
