"""Independent immutable annual published lake-statistics staging checks."""
import argparse,calendar,collections,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(folder):
    m=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    for a in m['artifacts']+[m['source_receipt'],m['scope_manifest']]:
        p=(ROOT/a['path']).resolve();assert p.is_relative_to(ROOT) and sha(p)==a['sha256']
    source=json.loads((ROOT/m['source_receipt']['path']).read_text(encoding='utf8'))['records']
    books=json.loads((folder/'source-books.json').read_text(encoding='utf8'))
    assert {b['source_sha256']for b in books}=={s['sha256']for s in source}
    bysha={s['sha256']:s for s in source}
    for s in source:assert sha(ROOT/s['raw_path'])==s['sha256']
    counts=collections.Counter();labels=collections.Counter();keys=set();years=collections.Counter()
    for line in (folder/'source-candidates.jsonl').read_text(encoding='utf8').splitlines():
        r=json.loads(line);s=bysha[r['source_sha256']]
        assert r['source_year']==s['year'] and r['unit']=='m' and r['vertical_datum']=='SOURCE_BALTIC_SYSTEM'
        assert r['source_table']in ('2.4','2.5') and not r['dwh_eligible'] and r['station_id']is None
        assert r['canonical_entity_id']is None
        key=(r['source_sha256'],r['source_waterbody_label'],r['sector_label'],r['statistic'],r['date'],r['period_start'])
        assert key not in keys;keys.add(key)
        if r['statistic']=='MONTHLY_MEAN':
            assert r['date']is None
            y,mo,day=map(int,r['period_start'].split('-'));assert day==1 and y==r['data_year']
            assert r['period_end']==f'{y}-{mo:02}-{calendar.monthrange(y,mo)[1]:02}'
        else:
            assert r['period_start']is None and r['period_end']is None
            assert r['date'].startswith(str(r['data_year']))
            assert r['date'].endswith('-12-31') if r['statistic']=='YEAR_END' else r['date'].endswith('-01')
        for p in r['waterbody_identity_source_proofs']:
            assert p['source_sha256']==r['source_sha256'] and p['waterbody_source_code']==r['waterbody_source_code']
        counts[r['statistic']]+=1;counts['cell:'+r['status']]+=1;years[s['year']]+=1
        labels[(r['source_waterbody_label'],r['waterbody_source_code'])]+=1
    assert len(keys)==m['candidate_records'] and dict(counts)==m['record_counts']
    for note in json.loads((folder/'book-methodology-notes.json').read_text(encoding='utf8')):
        assert hashlib.sha256(note['native_page_text'].encode()).hexdigest()==note['native_text_sha256']
    return {'status':'VERIFIED_STAGING_ONLY','manifest_sha256':sha(folder/'manifest.json'),'books':len(books),'records':len(keys),'counts':dict(counts),'records_by_year':dict(years),'source_label_code_inventory':[{'label':k[0],'source_code':k[1],'records':v}for k,v in labels.items()],'limitations':['No canonical assignment, DWH or KG writes.','Values are published statistics, not recomputed post means.','Source-year methods may differ; retained context is not exhaustive human review.']}
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--folder',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
    result=verify(a.folder.resolve())
    with a.output.open('x',encoding='utf8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in result.items()if k!='source_label_code_inventory'}))
