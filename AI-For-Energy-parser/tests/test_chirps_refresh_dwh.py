import copy
import pytest
from src.orchestration import basin_refresh as r


def sample():
    return {'boundary_sha256':'boundary','assets':[{'asset_id':'asset_a','path':'a.tif','sha256':'pixels','source_url':'https://provider/a',
        'metadata':{'dataset_id':'chirps','source':{'month':'2024-01'},'publication_path':'new.json','publication_sha256':'new'}}], 'records':[]}


def document(payload):
    a=payload['assets'][0]
    return {'asset_id':a['asset_id'],'source_id':r.CHIRPS_SOURCE_ID,'original_filename':'a.tif','source_url':a['source_url'],
        'detected_format':'tif','sha256':a['sha256'],'bronze_path':a['path'],
        'metadata':{**copy.deepcopy(a['metadata']),'publication_path':'old.json','publication_sha256':'old',
                    'boundary_sha256':'boundary','artifact_role':'DERIVED_OR_CLIPPED_SPATIAL_ASSET'}}


def test_same_pixels_reuse_original_document_provenance_without_mutating_input():
    p=sample(); original=copy.deepcopy(p);doc=document(p)
    result=r.reuse_document_provenance(p,{'asset_a':doc})
    assert result['assets'][0]['metadata']['publication_path']=='old.json'
    assert p==original


@pytest.mark.parametrize('field,value',[('sha256','changed'),('source_url','wrong'),('bronze_path','other.tif'),('source_id','other')])
def test_changed_document_identity_is_rejected(field,value):
    p=sample();d=document(p);d[field]=value
    with pytest.raises(ValueError):r.reuse_document_provenance(p,{'asset_a':d})


def test_scientific_metadata_conflict_is_not_hidden_by_provenance_reuse():
    p=sample();d=document(p);d['metadata']['source']['month']='2024-02'
    with pytest.raises(ValueError):r.reuse_document_provenance(p,{'asset_a':d})


def test_new_assets_keep_new_publication_proof():
    assert r.reuse_document_provenance(sample(),{})==sample()


def test_dwh_mode_requires_explicit_apply():
    with pytest.raises(ValueError,match='apply'):
        r.refresh_chirps(['2024-01'],load_dwh=True)


def dwh_fixture(tmp_path,monkeypatch):
    import json
    from scripts import ingest_chirps_basin_context as loader
    from backend.analytics import service
    (tmp_path/'addition.json').write_text('{}')
    p=sample();p['assets'][0]['metadata'].update(publication_path='addition.json',publication_sha256=r.file_sha(tmp_path/'addition.json'))
    class Result:
        def mappings(self):return []
        def scalar_one(self):return 123
    class Connection:
        class Dialect:name='postgresql'
        dialect=Dialect()
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def execute(self,*args):return Result()
    class DB:
        def connect(self):return Connection()
        def dispose(self):pass
    monkeypatch.setattr(r,'PROJECT',tmp_path)
    monkeypatch.setattr(service,'engine',lambda:DB())
    monkeypatch.setattr(loader,'prepare',lambda path:(copy.deepcopy(p),{'observations':[{}]}))
    monkeypatch.setattr(loader,'check_duplicates',lambda *args:None)
    monkeypatch.setattr(loader,'readback',lambda *args:{'context_rows_exactly_compared':2,'documents_verified':1})
    return loader


def test_verify_stage_has_no_ingester_call(tmp_path,monkeypatch):
    loader=dwh_fixture(tmp_path,monkeypatch)
    def forbidden(*args,**kwargs):raise AssertionError('verify attempted ingestion')
    monkeypatch.setattr(loader,'ingest',forbidden)
    receipt=r.execute_dwh_stage(tmp_path,apply=False)
    assert receipt['instrument_observations_before']==receipt['instrument_observations_after']==123
    assert receipt['context_rows_exactly_compared']==2
    assert not (tmp_path/'dwh-ingestion.json').exists()


def test_apply_and_zero_insert_replay_preserve_initial_receipt(tmp_path,monkeypatch):
    loader=dwh_fixture(tmp_path,monkeypatch)
    outcomes=iter([2,0])
    monkeypatch.setattr(loader,'ingest',lambda *args,**kwargs:{'inserted_context':next(outcomes),'applied':True})
    r.execute_dwh_stage(tmp_path,apply=True)
    before=(tmp_path/'dwh-ingestion.json').read_bytes()
    r.execute_dwh_stage(tmp_path,apply=True)
    assert (tmp_path/'dwh-ingestion.json').read_bytes()==before


def test_changed_original_publication_proof_rejects_before_ingest(tmp_path,monkeypatch):
    loader=dwh_fixture(tmp_path,monkeypatch)
    (tmp_path/'addition.json').write_text('{"changed":true}')
    monkeypatch.setattr(loader,'ingest',lambda *args,**kwargs:pytest.fail('ingested before proof validation'))
    with pytest.raises(ValueError,match='publication proof'):
        r.execute_dwh_stage(tmp_path,apply=True)
