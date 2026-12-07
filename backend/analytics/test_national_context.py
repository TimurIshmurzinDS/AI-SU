import json
from pathlib import Path
from backend.analytics.national_context import national_context


def test_missing_context_is_unavailable_not_zero(tmp_path):
    result = national_context(tmp_path / 'missing.json')
    assert result['status'] == 'unavailable'
    assert result['observations'] == []
    assert result['causal_claim_allowed'] is False


def test_published_context_preserves_units_years_and_source_urls():
    result = national_context()
    assert result['status'] == 'ok'
    assert len(result['observations']) == 18
    assert {r['country_iso3'] for r in result['observations']} == {'KAZ'}
    assert all(r['source_url'].startswith('https://api.worldbank.org/') for r in result['observations'])
    assert result['scope'] == 'NATIONAL_CONTEXT_ONLY'
    assert all('raw_response' not in s for s in result['sources'])


def test_context_cannot_be_relabelled_plant_evidence(tmp_path):
    source = Path(__file__).resolve().parents[2] / 'data/assessment_context/world_bank_kaz_2020_2025.json'
    document = json.loads(source.read_text(encoding='utf-8'))
    document['scope'] = 'PLANT_IMPACT'
    target = tmp_path / 'bad.json'
    target.write_text(json.dumps(document), encoding='utf-8')
    assert national_context(target)['status'] == 'unavailable'


def test_container_mounts_external_context_from_dataset():
    root = Path(__file__).resolve().parents[2]
    compose = (root / 'docker-compose.yml').read_text(encoding='utf-8')
    dockerfile = (root / 'Dockerfile').read_text(encoding='utf-8')
    assert '/app/data/assessment_context' in compose
    assert '/app/data/assessment_context' in dockerfile
    assert 'COPY data/assessment_context/' not in dockerfile
