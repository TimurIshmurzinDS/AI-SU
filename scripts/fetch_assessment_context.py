"""Fetch bounded official World Bank national context, never plant outcomes.

Run: python scripts/fetch_assessment_context.py
No credentials. Raw responses and metadata are retained with SHA-256 hashes.
The prior published snapshot is untouched if any download or validation fails.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
INDICATORS = {
    'SP.POP.TOTL': ('Population, total', 'people'),
    'NY.GDP.MKTP.CD': ('GDP (current US$)', 'current USD'),
    'SL.UEM.TOTL.ZS': ('Unemployment, total (% of total labor force) (modeled ILO estimate)', 'percent_of_labor_force'),
}


def normalize_series(data: object, indicator: str, unit: str) -> list[dict]:
    if not isinstance(data, list) or len(data) != 2 or not isinstance(data[0], dict) or not isinstance(data[1], list):
        raise ValueError('Unexpected World Bank response')
    if data[0].get('pages') != 1 or int(data[0].get('total', -1)) != len(data[1]):
        raise ValueError('Incomplete/paginated response; refusing partial publication')
    rows, years = [], set()
    for row in data[1]:
        if not isinstance(row, dict) or row.get('countryiso3code') != 'KAZ' or row.get('indicator', {}).get('id') != indicator:
            raise ValueError('Country or indicator mismatch')
        year = int(row['date'])
        if year not in range(2020, 2026) or year in years:
            raise ValueError('Duplicate or out-of-range year')
        years.add(year)
        value = row.get('value')
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0):
            raise ValueError('Invalid observation value')
        rows.append({'country_iso3': 'KAZ', 'year': year, 'indicator_id': indicator,
                     'indicator_name': row['indicator'].get('value'), 'value': value,
                     'unit': unit, 'scope': 'NATIONAL_CONTEXT_ONLY',
                     'missing': value is None})
    return rows


def fetch_context() -> dict:
    retrieved_at = datetime.now(timezone.utc).isoformat()
    sources, observations = [], []
    for indicator, (name, unit) in INDICATORS.items():
        url = f'https://api.worldbank.org/v2/country/KAZ/indicator/{indicator}?format=json&date=2020:2025&per_page=100'
        metadata_url = f'https://api.worldbank.org/v2/indicator/{indicator}?format=json'
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        metadata_response = requests.get(metadata_url, timeout=30)
        metadata_response.raise_for_status()
        raw, metadata = response.json(), metadata_response.json()
        if not isinstance(metadata, list) or len(metadata) != 2 or not isinstance(metadata[1], list) or not metadata[1] or metadata[1][0].get('id') != indicator or metadata[1][0].get('name') != name:
            raise ValueError('Indicator metadata does not match declared unit interpretation')
        rows = normalize_series(raw, indicator, unit)
        if len(rows) != 6:
            raise ValueError('Expected all six requested years, including explicit null observations')
        sources.append({'indicator_id': indicator, 'url': url, 'metadata_url': metadata_url,
                        'retrieved_at': retrieved_at, 'raw_response': raw, 'metadata': metadata,
                        'response_sha256': hashlib.sha256(response.content).hexdigest(),
                        'metadata_sha256': hashlib.sha256(metadata_response.content).hexdigest()})
        for row in rows:
            row.update(source_url=url, retrieved_at=retrieved_at)
        observations.extend(rows)
    return {'schema_version': 'assessment-national-context-v1', 'retrieved_at': retrieved_at,
            'scope': 'NATIONAL_CONTEXT_ONLY', 'causal_claim_allowed': False,
            'limitations': ['Country aggregates cannot establish basin, plant or household effects.',
                            'GDP is current USD; do not interpret as real economic growth.',
                            'Unemployment is a modeled ILO estimate; revisions may occur.'],
            'sources': sources, 'observations': observations}


def main() -> None:
    result = fetch_context()
    directory = ROOT / 'data' / 'assessment_context'
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / 'world_bank_kaz_2020_2025.json'
    temporary = destination.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(destination)
    print(f'Published {len(result["observations"])} national context observations to {destination}')


if __name__ == '__main__':
    main()
