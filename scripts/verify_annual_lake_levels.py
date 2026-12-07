"""Verify frozen annual lake-level staging and its conservative identity gates."""
import argparse,calendar,collections,datetime,gzip,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'AI-For-Energy-parser'),str(ROOT)]
from src.facts.adapters.annual_lake_levels import canonical_site_status
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--folder',type=Path,required=True);ap.add_argument('--receipt',type=Path,required=True);args=ap.parse_args();folder=args.folder
    m=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    for a in m['artifacts']:assert sha(ROOT/a['path'])==a['sha256']
    books=json.loads((folder/'source-books.json').read_text(encoding='utf8'))
    source_receipt=ROOT/m['source_receipt']['path'];assert sha(source_receipt)==m['source_receipt']['sha256']
    expected_sources=json.loads(source_receipt.read_text(encoding='utf8'))['records']
    assert {(b['year'],b['source_sha256'])for b in books}=={(b['year'],b['sha256'])for b in expected_sources}
    for b in books:assert sha(ROOT/b['source_raw_path'])==b['source_sha256']
    stations,boundary,_=reviewed_stations(ROOT,[],ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');providers={s['station_code']:s for s in stations}
    notes=json.loads((folder/'book-methodology-notes.json').read_text(encoding='utf8'))
    for note in notes:assert hashlib.sha256(note['native_page_text'].encode()).hexdigest()==note['native_text_sha256']
    inventory=json.loads((folder/'page-inventory.json').read_text(encoding='utf8'));pages={(p['source_year'],p['source_page']):p for p in inventory};assert len(pages)==len(inventory)
    registries={r['year']:r['mappings']for r in json.loads((folder/'same-book-registries.json').read_text(encoding='utf8'))}
    seen=set();counts=collections.Counter();perpage=collections.Counter();sites=collections.Counter();codes=set()
    for name,mapped in [('daily-candidates.jsonl.gz',True),('unmapped-source-candidates.jsonl.gz',False)]:
        with gzip.open(folder/name,'rt',encoding='utf8')as f:
            for line in f:
                row=json.loads(line);date=datetime.date.fromisoformat(row['date']);assert date.year==row['source_year']
                assert row['candidate_id']not in seen;seen.add(row['candidate_id']);assert row['dwh_eligible']is False
                proof=row['station_identity_proof'];assert proof==registries[date.year][proof['ordinal']]
                assert proof['source_sha256']==row['source_sha256'] and proof['station_code']==row['station_code']
                assert row['unit']=='cm' and row['parameter']=='water_level' and row['source_table']=='2.3'
                assert row['datum_basis']=='LEVEL_RELATIVE_TO_SOURCE_POST_ZERO_NO_ELEVATION_CONVERSION' and math.isfinite(row['datum_zero_m'])
                assert row['boundary_sha256']==boundary
                site=canonical_site_status(proof,providers.get(row['station_code']));assert site==row['canonical_identity_status']
                if mapped:assert site=='EXACT_CODE_WATERBODY_AND_SITE' and row['canonical_entity_id']==providers[row['station_code']]['canonical_entity_id']
                else:assert row['canonical_entity_id']is None
                if row['cell_status'].startswith('NUMERIC'):assert math.isfinite(row['value'])
                else:assert row['value']is None
                counts[row['status']]+=1;counts['cell:'+row['cell_status']]+=1;sites[site]+=1;perpage[(date.year,row['source_page'])]+=1;codes.add(row['station_code'])
    assert dict(counts)==m['record_counts']
    for key,n in perpage.items():assert n==365+calendar.isleap(key[0]) and n+pages[key]['invalid_calendar_blank_cells']==372
    expected={k for k,p in pages.items()if p['status']in ['CANONICAL_ID_VERIFIED_STAGING','UNMAPPED_PROVIDER_STATION_QUARANTINE']};assert set(perpage)==expected
    receipt={'status':'VERIFIED_SOURCE_STAGING_NOT_DWH_READY','manifest_sha256':sha(folder/'manifest.json'),'books':len(books),'candidate_records':len(seen),'record_counts':dict(counts),'canonical_identity_counts':dict(sites),'provider_codes':sorted(codes),'decoded_pages':len(perpage),'retained_note_or_context_pages':len(notes),'dwh_writes':0,'checks':['all artifacts/raw PDF SHA','all source receipt books','unique source candidate IDs','date/calendar grids','exact same-book register proof','canonical code/waterbody/site guard','null canonical for uncertain identity including14911','unit and explicit local datum','numeric/null invariants','notes textSHA']}
    with args.receipt.open('x',encoding='utf8')as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
    print(json.dumps(receipt))
if __name__=='__main__':main()
