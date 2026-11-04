"""Serve the bounded published national context without raw download payloads."""
import json
from pathlib import Path

_SNAPSHOT = Path(__file__).resolve().parents[2] / 'data/assessment_context/world_bank_kaz_2020_2025.json'


def national_context(path: Path = _SNAPSHOT):
    unavailable = {'status': 'unavailable', 'scope': 'NATIONAL_CONTEXT_ONLY',
                   'causal_claim_allowed': False, 'observations': [], 'sources': [],
                   'limitations': ['National context snapshot unavailable or invalid.']}
    try:
        document = json.loads(path.read_text(encoding='utf-8'))
        if (document.get('schema_version') != 'assessment-national-context-v1'
                or document.get('scope') != 'NATIONAL_CONTEXT_ONLY'
                or document.get('causal_claim_allowed') is not False):
            return unavailable
        rows = document['observations']
        if len(rows) != 18 or any(r.get('country_iso3') != 'KAZ'
                                 or r.get('scope') != 'NATIONAL_CONTEXT_ONLY'
                                 or not str(r.get('source_url', '')).startswith('https://api.worldbank.org/')
                                 for r in rows):
            return unavailable
        return {**document, 'status': 'ok',
                'sources': [{k: v for k, v in source.items() if k not in {'raw_response', 'metadata'}}
                            for source in document['sources']]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return unavailable
