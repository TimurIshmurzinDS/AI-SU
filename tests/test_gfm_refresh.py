import sys
from pathlib import Path
from datetime import date
import pytest
from shapely.geometry import box,mapping
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'AI-For-Energy-parser'))
from src.orchestration import gfm_refresh as gfm

def item(identifier='a',day='2024-06-01T00:00:00Z',geometry=None):
    return {'id':identifier,'properties':{'datetime':day},'geometry':mapping(geometry or box(0,0,2,2)),'assets':{b:{'href':'https://data.eodc.eu/'+b+'.tif'} for b in gfm.BANDS}}

def test_completed_month_only():
    assert gfm.month_period('2024-02',today=date(2024,3,1))==('2024-02-01','2024-02-29')
    for month in ['2024-2','2024-13','2024-03','2099-01']:
        with pytest.raises(ValueError):gfm.month_period(month,today=date(2024,3,1))

def test_exact_spatial_selection_and_duplicate_date_guards():
    rows=[item(),item('outside',geometry=box(5,5,6,6))]
    assert [x['id']for x in gfm.select_items(rows,box(0,0,1,1),('2024-06-01','2024-06-30'))]==['a']
    with pytest.raises(ValueError,match='Duplicate'):gfm.select_items([item(),item()],box(0,0,1,1),('2024-06-01','2024-06-30'))
    with pytest.raises(ValueError,match='period'):gfm.select_items([item(day='2024-07-01T00:00:00Z')],box(0,0,1,1),('2024-06-01','2024-06-30'))

def test_full_pagination_counts_and_no_external_next_url():
    pages=[{'features':[item()],'numberMatched':2,'links':[{'rel':'next','href':'https://stac.eodc.eu/api/v1/search?token=x'}]}, {'features':[item('b')],'numberMatched':2,'links':[]}]
    calls=[]
    def fetch(method,url,body):calls.append((method,url,body));return pages.pop(0)
    catalog,proof=gfm.fetch_catalog({},fetch)
    assert len(catalog['features'])==2 and len(proof)==2 and len(calls)==2
    with pytest.raises(ValueError,match='Untrusted'):gfm.fetch_catalog({},lambda *a:{'features':[],'links':[{'rel':'next','href':'https://evil.invalid/'}]})

def test_incomplete_catalog_is_not_success():
    with pytest.raises(ValueError,match='count'):gfm.fetch_catalog({},lambda *a:{'features':[item()],'numberMatched':2,'links':[]})

def test_period_identity_cannot_duplicate_changed_same_month_values():
    from scripts.ingest_basin_continuation import context_asset_id
    data={'period_start':'2024-07-01','context_identity_namespace':'cems-gfm:2024-07:native20-nearest300-qa-v1'}
    a={'role':'flood-detection-count','sha256':'a'*64}
    assert context_asset_id('gfm',data,a)==context_asset_id('gfm',data,dict(a,sha256='b'*64))
    assert context_asset_id('gfm',{},a)=='asset_'+'a'*32

def context_fixture(tmp_path):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from test_ingest_basin_geoai_context import fixture
    from scripts.ingest_basin_geoai_context import ingest
    db,payload=fixture(tmp_path)
    payload['records'][0].update(metric='gfm_evaluable_fraction',value_numeric=0.5,unit='fraction')
    payload['records'][0]['metadata'].update(period_start='2024-06-01',period_end='2024-06-30')
    ingest(payload,db,root=tmp_path,apply=True)
    return db,payload

def test_document_fields_read_back_and_changed_same_period_asset_rejected(tmp_path):
    from copy import deepcopy
    from sqlalchemy import text
    db,payload=context_fixture(tmp_path)
    assert gfm.exact_readback(payload,db)['documents_exactly_compared']==1
    gfm.reject_period_duplicates(payload,db)
    other=deepcopy(payload);other['records'][0]['asset_id']='changed'
    with pytest.raises(ValueError,match='same-period'):gfm.reject_period_duplicates(other,db)
    # An acquisition on the same day is a distinct statistic from the monthly summary.
    other['records'][0]['metadata']['acquisition_datetime']='2024-06-01T12:00:00Z'
    gfm.reject_period_duplicates(other,db)
    with db.begin()as c:c.execute(text("UPDATE dim_document SET source_url='wrong'"))
    with pytest.raises(ValueError,match='document'):gfm.exact_readback(payload,db)

def test_kazakhstan_document_source_readback(tmp_path):
    from sqlalchemy import text
    from test_ingest_basin_geoai_context import fixture
    from scripts.ingest_basin_geoai_context import ingest
    db,payload=fixture(tmp_path)
    payload['scope_id']='balkhash-alakol-kz-v1'
    with db.begin() as c:c.execute(text("UPDATE reviewed_basin_reference_feature SET scope_id='balkhash-alakol-kz-v1'"))
    ingest(payload,db,root=tmp_path,apply=True)
    assert gfm.exact_readback(payload,db)['documents_exactly_compared']==1

def test_pagination_is_bounded():
    count=0
    def fetch(*args):
        nonlocal count
        count+=1
        return {'features':[],'links':[{'rel':'next','href':'https://stac.eodc.eu/api/v1/search?page='+str(count)}]}
    with pytest.raises(ValueError,match='limit'):gfm.fetch_catalog({},fetch)
    assert count==1000


def test_incomplete_native_retry_requires_optin_and_preserves_proof(tmp_path,monkeypatch):
    import json
    monkeypatch.setattr(gfm,'ROOT',tmp_path)
    publication=tmp_path/'publication';publication.mkdir()
    attempt=tmp_path/'attempt';attempt.mkdir()
    selectedpath=tmp_path/'selected.json';selectedpath.write_text('{}')
    cached=publication/'cached.tif';cached.write_bytes(b'original')
    good={'item_id':'a','band':gfm.BANDS[0],'path':'publication/cached.tif','sha256':gfm.digest(cached)}
    prior=[good,{'item_id':'a','band':gfm.BANDS[1],'error':'timeout'}]
    ledger=publication/'source-ledger.json';ledger.write_text(json.dumps(prior))
    original=ledger.read_bytes();calls=[]
    def acquire(*args):
        calls.append(args)
        rows=[good]
        for band in gfm.BANDS[1:]:
            p=publication/(band+'.tif');p.write_bytes(b'new')
            rows.append({'item_id':'a','band':band,'path':p.relative_to(tmp_path).as_posix(),'sha256':gfm.digest(p)})
        ledger.write_text(json.dumps(rows))
    monkeypatch.setattr(gfm,'command',acquire)
    with pytest.raises(ValueError,match='allow-download'):
        gfm.acquire_native(publication,selectedpath,[item()],attempt,allow_download=False)
    assert ledger.read_bytes()==original and not calls
    assert gfm.acquire_native(publication,selectedpath,[item()],attempt,allow_download=True)
    assert len(calls)==1 and cached.read_bytes()==b'original'
    assert (attempt/'source-ledger-before-retry.json').read_bytes()==original
    assert not gfm.acquire_native(publication,selectedpath,[item()],attempt,allow_download=True)
    assert len(calls)==1


def test_native_retry_cannot_change_verified_file_or_published_manifest(tmp_path,monkeypatch):
    import json
    monkeypatch.setattr(gfm,'ROOT',tmp_path)
    publication=tmp_path/'publication';publication.mkdir()
    attempt=tmp_path/'attempt';attempt.mkdir()
    cached=publication/'cached.tif';cached.write_bytes(b'changed')
    ledger=publication/'source-ledger.json'
    ledger.write_text(json.dumps([{'item_id':'a','band':gfm.BANDS[0],'path':'publication/cached.tif','sha256':'0'*64}]))
    monkeypatch.setattr(gfm,'command',lambda *a:pytest.fail('must not invoke downloader'))
    with pytest.raises(ValueError,match='Native cache changed'):
        gfm.acquire_native(publication,tmp_path/'selected.json',[item()],attempt,allow_download=True)
    ledger.write_text(json.dumps([{'item_id':'a','band':gfm.BANDS[0],'error':'timeout'}]))
    (publication/'manifest.json').write_text('{}')
    with pytest.raises(ValueError,match='published'):
        gfm.acquire_native(publication,tmp_path/'selected.json',[item()],attempt,allow_download=True)
