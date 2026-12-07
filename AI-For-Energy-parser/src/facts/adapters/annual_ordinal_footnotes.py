"""Resolve PDF superscript footnotes using geometry and exact same-book identities.

The marker remains in provenance. This does not interpret the footnote or approve
loading; it only distinguishes a typeset station ordinal from its raised marker.
"""
import re

from .kazhydromet_annual_daily import normalized_label

VERSION = 'annual-ordinal-superscript-v1'


def ordinal_aliases(native_dict, archive_year, registry):
    aliases = {}
    ambiguous = set()
    for block in native_dict['blocks']:
        for line in block.get('lines', []):
            spans = [s for s in line['spans'] if s['text'].strip()]
            if len(spans) < 3:
                continue
            main, marker, tail = spans[:3]
            ordinal, note = main['text'].strip(), marker['text'].strip()
            if not re.fullmatch(r'\d{1,3}', ordinal) or not re.fullmatch(r'[1-9]', note):
                continue
            suffix = ''.join(s['text'] for s in spans[2:])
            if not re.match(r'^\.\s*\S', suffix):
                continue
            raw_ordinal = ordinal + note
            # Never overwrite an actual independent registry ordinal.
            if raw_ordinal in registry or ordinal not in registry:
                continue
            proof = registry[ordinal]
            if proof['source_year'] != archive_year:
                continue
            if normalized_label(suffix[1:]) != normalized_label(proof['station_label']):
                continue
            size = main['size']
            if not (marker['flags'] & 1 and marker['size'] <= size * .8
                    and main['origin'][1] - marker['origin'][1] >= size * .2
                    and abs(tail['origin'][1] - main['origin'][1]) <= size * .15
                    and -.5 <= marker['bbox'][0] - main['bbox'][2] <= 2
                    and -.5 <= tail['bbox'][0] - marker['bbox'][2] <= 2):
                continue
            entry = proof | {'typographic_ordinal_proof': {
                'version': VERSION, 'native_ordinal_text': raw_ordinal,
                'registry_ordinal': ordinal, 'source_marker': note,
                'source_marker_meaning': 'UNINTERPRETED_REQUIRES_SOURCE_NOTE_REVIEW',
                'native_spans': spans, 'line_bbox': line['bbox'],
                'identity_basis': 'RAISED_SMALLER_FLAGGED_DIGIT_AND_EXACT_SAME_BOOK_STATION_LABEL'}}
            if raw_ordinal in aliases:
                ambiguous.add(raw_ordinal)
            else:
                aliases[raw_ordinal] = entry
    return {key: value for key, value in aliases.items() if key not in ambiguous}
