"""Read-only integrity/accounting validation of annual source-qualified staging."""
import argparse, calendar, collections, datetime, gzip, hashlib, json, math
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(folder):
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    for artifact in manifest['artifacts']:
        path=ROOT/artifact['path']
        assert path.is_relative_to(ROOT) and sha(path)==artifact['sha256']
        assert path.stat().st_size==artifact['bytes']
    pages=json.loads((folder/'page-table-inventory.json').read_text(encoding='utf-8'))
    books=json.loads((folder/'source-books.json').read_text(encoding='utf-8'))
    quarantine=json.loads((folder/'quarantine.json').read_text(encoding='utf-8'))
    assert {b['year']for b in books}==set(range(2001,2025))
    assert len(pages)==sum(b['pages']for b in books)==manifest['page_count']
    assert dict(collections.Counter(p['status']for p in pages))==manifest['page_status_counts']
    assert len(quarantine)==manifest['page_status_counts']['QUARANTINED']
    source_by_year={b['year']:b for b in books}
    for book in books:assert sha(ROOT/book['raw_path'])==book['sha256']
    expected={(p['year'],p['page']):p for p in pages if p['status']=='TYPED_SOURCE_CANDIDATES'}
    registry_path=folder/'annual-ordinal-registry.json'
    registries={r['year']:r['mappings']for r in json.loads(registry_path.read_text(encoding='utf-8'))}if registry_path.exists()else {}
    seen=set();counts=collections.Counter();status=collections.Counter();parameters=collections.Counter();stations=set();identity_counts=collections.Counter()
    with gzip.open(folder/'daily-candidates.jsonl.gz','rt',encoding='utf-8')as rows:
        for line in rows:
            row=json.loads(line);date=datetime.date.fromisoformat(row['date'])
            key=(row['source_year'],row['source_page']);assert key in expected
            assert date.year==row['source_year']
            assert row['candidate_id']not in seen;seen.add(row['candidate_id'])
            assert row['source_sha256']==source_by_year[date.year]['sha256']
            assert row['scope_id']==manifest['scope_id'] and row['boundary_sha256']==manifest['boundary_sha256']
            assert row['dwh_eligible']is False
            basis=row.get('station_identity_basis','EXPLICIT_PROVIDER_CODE_IN_DAILY_HEADER')
            identity_counts[basis]+=1
            if basis=='SAME_PDF_TABLE_1_1_ORDINAL_AND_EXACT_LABEL':
                proof=row['station_identity_proof'];assert proof==registries[date.year][proof['ordinal']]
                assert proof['station_code']==row['station_code'] and proof['source_sha256']==row['source_sha256']
                assert proof['source_year']==date.year and proof['source_table']=='1.1'
            assert (row['parameter'],row['unit'])in {('water_level','cm'),('discharge','m3/s')}
            if row['status'].startswith('NUMERIC'):
                assert isinstance(row['value'],(float,int)) and math.isfinite(row['value'])
            else:assert row['value']is None
            counts[key]+=1;status[row['status']]+=1;parameters[row['parameter']]+=1;stations.add(row['station_code'])
    assert len(seen)==manifest['candidate_records']
    assert dict(status)==manifest['record_status_counts']
    assert set(counts)==set(expected)
    for (year,page),count in counts.items():
        assert count==365+calendar.isleap(year)
        assert count+expected[(year,page)]['invalid_calendar_blank_cells']==372
    assert sum(p['invalid_calendar_blank_cells']for p in expected.values())==manifest['invalid_calendar_blank_cells_excluded']
    return {'status':'VERIFIED_SOURCE_STAGING_NOT_DWH_READY','manifest_sha256':sha(folder/'manifest.json'),
            'books':len(books),'pages':len(pages),'typed_pages':len(expected),'quarantined_pages':len(quarantine),
            'candidate_records':len(seen),'record_status_counts':dict(status),'parameter_counts':dict(parameters),
            'station_count':len(stations),'station_identity_counts':dict(identity_counts),'invalid_calendar_blank_cells_excluded':manifest['invalid_calendar_blank_cells_excluded'],
            'checks':['all artifact and raw PDF hashes','all 24 annual books and every PDF page accounted',
                      'unique candidate identities','calendar/date/source-year consistency','full grid accounting',
                      'explicit parameter/unit identity','finite numeric values and null unknowns','scope/boundary equality','DWH review gate retained']}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--folder',type=Path,required=True);ap.add_argument('--receipt',type=Path,required=True);args=ap.parse_args()
    result=verify(args.folder.resolve());args.receipt.parent.mkdir(parents=True,exist_ok=True)
    with args.receipt.open('x',encoding='utf-8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result))
