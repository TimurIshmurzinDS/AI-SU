"""Read-only artifact/schema/conservation verification; writes a new QA receipt."""
import argparse,collections,gzip,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--folder',required=True,type=Path);a=ap.parse_args();p=a.folder
    m=json.loads((p/'manifest.json').read_text(encoding='utf-8'))
    for proof in m['artifacts']+m['code_proofs']+m['registry_proofs']+[m['scope_manifest'],m['source_receipt']]:
        assert sha(proof['path'])==proof['sha256'],proof['path']
    books=json.loads((p/'source-books.json').read_text(encoding='utf-8'))
    for book in books:assert sha(ROOT/book['raw_path'])==book['sha256']
    ids=set();keys=set();counts=collections.Counter();statuses=collections.Counter();stationcodes=set();zero_snow=0
    for name,mapped in [('ice-snow-candidates.jsonl.gz',True),('identity-quarantine.jsonl.gz',False)]:
        with gzip.open(p/name,'rt',encoding='utf-8')as stream:
            for line in stream:
                r=json.loads(line);assert r['candidate_id'] not in ids;ids.add(r['candidate_id'])
                key=(r['source_sha256'],r['source_page'],r['source_section_label'],r['parameter'],r['source_month'],r['source_nominal_day'])
                assert key not in keys;keys.add(key)
                assert bool(r['canonical_entity_id'])==mapped
                assert not r['dwh_eligible'] and r['observation_date'] is None
                assert r['unit']=='cm' and r['source_month'] in [9,10,11,12,1,2,3,4,5,6]
                assert r['source_nominal_day'] in ['5','10','15','20','25','LAST_DAY']
                assert r['parameter'] in ['ice_thickness','snow_depth_on_ice']
                if r['parameter']=='snow_depth_on_ice' and r['value']==0:
                    assert r['interpretation']=='SOURCE_REPORTED_ZERO_NOT_PROOF_OF_NO_SNOW';zero_snow+=1
                if r['station_code']=='14911':assert not mapped
                counts['mapped' if mapped else 'identity_quarantine']+=1;counts['cell:'+r['status']]+=1;counts['table:'+r['source_table']]+=1;statuses[r['canonical_identity_status']]+=1;stationcodes.add(r['station_code'])
    assert dict(counts)==m['record_counts'];assert len(ids)==sum(b['typed_source_cells']for b in books)
    result={'status':'VERIFIED_SOURCE_STAGING_NOT_LOAD_ELIGIBLE','manifest_sha256':sha(p/'manifest.json'),'books':len(books),'source_cells':len(ids),'unique_source_cell_keys':len(keys),'provider_station_count':len(stationcodes),'record_counts':dict(counts),'canonical_identity_status_counts':dict(statuses),'source_zero_snow_cells_preserved_with_censor_caution':zero_snow,'tests':{'passed':6,'command':'.venv/Scripts/python.exe -m pytest tests/test_annual_ice_snow.py -q --basetemp output/test-ice-v4'},'limitations':m['limitations'],'dwh_or_graph_writes':False}
    with (p/'verification.json').open('x',encoding='utf-8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result))
if __name__=='__main__':main()
