import hashlib
import json
import io

import pytest
from sqlalchemy import create_engine, inspect, text

from scripts.ingest_ili_balkhash_hpp_evidence import ingest_pilot_evidence
from scripts.ingest_ili_balkhash_hpp_evidence import fetch_missing_sources


def fixture(tmp_path):
    source = tmp_path / "source.html"
    source.write_text("Official design head 471.4 m", encoding="utf-8")
    payload = {"schema_version": "ili-balkhash-hpp-evidence/v1", "sources": [{
        "source_id": "official", "url": "https://example.org/plant", "retrieved_at": "2026-11-04T07:00:00+00:00",
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "local_path": "source.html",
        "publisher": "Official operator", "document_title": "Plant", "metadata": {},
    }], "facts": [{
        "evidence_id": "head-1", "source_id": "official", "entity_id": "hpp-1", "metric": "design_head_m",
        "value_numeric": 471.4, "value_text": None, "unit": "m", "period_start": None, "period_end": None,
        "reporting_year": None, "temporal_basis": "DESIGN_PARAMETER", "source_locator": "design head bullet",
        "metadata": {"limitations": ["Not observed operating net head"]},
    }]}
    db = create_engine("sqlite://")
    with db.begin() as connection:
        connection.execute(text("CREATE TABLE dim_entity(entity_id TEXT PRIMARY KEY)"))
        connection.execute(text("INSERT INTO dim_entity VALUES ('hpp-1')"))
        connection.execute(text("CREATE TABLE original_generation(value DOUBLE)"))
        connection.execute(text("INSERT INTO original_generation VALUES (123)"))
    return payload, db


def test_dryrun_no_mutation_then_idempotent_additive_apply(tmp_path):
    payload, db = fixture(tmp_path)
    result = ingest_pilot_evidence(payload, db, root=tmp_path)
    assert result["mode"] == "DRY_RUN"
    assert "fact_pilot_evidence" not in inspect(db).get_table_names()
    for _ in range(2):
        assert ingest_pilot_evidence(payload, db, root=tmp_path, apply=True)["mode"] == "APPLIED"
    with db.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM fact_pilot_evidence")).scalar_one() == 1
        row = connection.execute(text("SELECT * FROM fact_pilot_evidence")).mappings().one()
        assert row["temporal_basis"] == "DESIGN_PARAMETER"
        assert row["period_start"] is None
        assert row["unit"] == "m"
        assert json.loads(row["metadata_json"])["limitations"]
        assert connection.execute(text("SELECT value FROM original_generation")).scalar_one() == 123


def test_unknown_entity_rejected_before_schema_creation(tmp_path):
    payload, db = fixture(tmp_path)
    payload["facts"][0]["entity_id"] = "not-present"
    with pytest.raises(ValueError, match="Unknown canonical"):
        ingest_pilot_evidence(payload, db, root=tmp_path, apply=True)
    assert "fact_pilot_evidence" not in inspect(db).get_table_names()


def test_tampered_archive_rejected(tmp_path):
    payload, db = fixture(tmp_path)
    (tmp_path / "source.html").write_text("changed")
    with pytest.raises(ValueError, match="checksum"):
        ingest_pilot_evidence(payload, db, root=tmp_path, apply=True)


@pytest.mark.parametrize("field,value", [("value_numeric", float("nan")), ("value_numeric", True),
    ("unit", "cm"), ("temporal_basis", "OBSERVED_REPORT"), ("source_id", "unknown")])
def test_invalid_fact_not_published(tmp_path, field, value):
    payload, db = fixture(tmp_path)
    payload["facts"][0][field] = value
    with pytest.raises(ValueError):
        ingest_pilot_evidence(payload, db, root=tmp_path, apply=True)
    assert "fact_pilot_evidence" not in inspect(db).get_table_names()


def test_duplicate_evidence_ids_rejected(tmp_path):
    payload, db = fixture(tmp_path)
    payload["facts"].append(dict(payload["facts"][0]))
    with pytest.raises(ValueError, match="Duplicate"):
        ingest_pilot_evidence(payload, db, root=tmp_path)


def test_fetch_missing_restores_exact_bytes_and_dryrun_leaves_db_unchanged(tmp_path, monkeypatch):
    payload, db = fixture(tmp_path)
    path = tmp_path / 'source.html'
    original = path.read_bytes()
    path.unlink()
    calls = []
    def download(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(original)
    monkeypatch.setattr('urllib.request.urlopen', download)
    assert fetch_missing_sources(payload, root=tmp_path) == 1
    assert path.read_bytes() == original
    assert fetch_missing_sources(payload, root=tmp_path) == 0
    assert len(calls) == 1 and calls[0][1] == 30
    assert ingest_pilot_evidence(payload, db, root=tmp_path)['mode'] == 'DRY_RUN'
    assert 'fact_pilot_evidence' not in inspect(db).get_table_names()


def test_fetch_rejects_changed_source_and_cleans_temporary_file(tmp_path, monkeypatch):
    payload, _ = fixture(tmp_path)
    (tmp_path / 'source.html').unlink()
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: io.BytesIO(b'changed source'))
    with pytest.raises(ValueError, match='checksum'):
        fetch_missing_sources(payload, root=tmp_path)
    assert not list(tmp_path.iterdir())


def test_fetch_validates_all_paths_before_network(tmp_path, monkeypatch):
    payload, _ = fixture(tmp_path)
    (tmp_path / 'source.html').unlink()
    payload['sources'].append(dict(payload['sources'][0], local_path='../escape.html'))
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: pytest.fail('Network must not be called'))
    with pytest.raises(ValueError, match='path'):
        fetch_missing_sources(payload, root=tmp_path)


def test_fetch_refuses_oversize_and_does_not_overwrite_existing(tmp_path, monkeypatch):
    payload, _ = fixture(tmp_path)
    path = tmp_path / 'source.html'
    path.write_bytes(b'existing')
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: pytest.fail('Existing file must not be downloaded'))
    assert fetch_missing_sources(payload, root=tmp_path) == 0
    assert path.read_bytes() == b'existing'
    path.unlink()
    monkeypatch.setattr('urllib.request.urlopen', lambda *a, **k: io.BytesIO(b'x' * 11))
    with pytest.raises(ValueError, match='size'):
        fetch_missing_sources(payload, root=tmp_path, max_bytes=10)
    assert not path.exists()


@pytest.mark.parametrize('metric,unit,value',[('dam_height_m','m',157),('regulatory_minimum_release_m3_s','m3/s',5.45)])
def test_descriptive_hydraulic_metrics_retain_source_basis(tmp_path,metric,unit,value):
    payload,db=fixture(tmp_path)
    payload['facts'][0].update(metric=metric,unit=unit,value_numeric=value,temporal_basis='DATED_SOURCE_REPORT')
    ingest_pilot_evidence(payload,db,root=tmp_path,apply=True)
    with db.connect() as c:
        row=c.execute(text('SELECT metric,temporal_basis FROM fact_pilot_evidence')).one()
    assert tuple(row)==(metric,'DATED_SOURCE_REPORT')
