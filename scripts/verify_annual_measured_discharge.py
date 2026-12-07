"""Independent native word/cell and all-book inventory readback, SELECT-free."""
import argparse,collections,gzip,hashlib,json,re
from datetime import date
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument('--folder',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/measured-discharge-v4')
    folder=p.parse_args().folder
    if not folder.is_absolute():folder=ROOT/folder
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    for a in manifest['artifacts']:assert sha(folder/a['name'])==a['sha256']
    books=json.loads((folder/'source-books.json').read_text(encoding='utf8'))
    docs={};mentions=[]
    for b in books:
        p=ROOT/b['raw_path'];assert sha(p)==b['sha256'];doc=pymupdf.open(p);docs[b['sha256']]=doc
        for i,page in enumerate(doc):
            if re.search(r'таблица\s*\.?\s*1\.4\b',page.get_text(),re.I):mentions.append((b['year'],i+1))
    inv=json.loads((folder/'page-inventory.json').read_text(encoding='utf8'))
    assert set(mentions)=={(p['source_year'],p['source_page'])for p in inv} and len(mentions)==len(inv)
    counts=collections.Counter();ids=set();last=None;words=None
    with gzip.open(folder/'measurements.jsonl.gz','rt',encoding='utf8') as f:
        for line in f:
            r=json.loads(line);assert r['candidate_id'] not in ids;ids.add(r['candidate_id'])
            loc=(r['source_sha256'],r['source_page'])
            if loc!=last:words=docs[loc[0]][loc[1]-1].get_text('words');last=loc
            ws=sorted([w for w in words if abs(w[1]-r['row_y'])<=1.5],key=lambda w:w[0])
            b=r['column_bounds'];cells=[' '.join(w[4]for w in ws if b[i]<=(w[0]+w[2])/2<b[i+1])for i in range(18)]
            assert cells==r['raw_cells'],(loc,r['measurement_number'])
            dm=re.fullmatch(r'(\d{1,2})\.(\d{2})(?:\s+(\d{1,2}):(\d{2}))?',cells[1]);assert dm
            assert r['date']==date(r['source_year'],int(dm[2]),int(dm[1])).isoformat()
            assert r['temporal_basis']=='SPOT_DISCHARGE_MEASUREMENT' and not r['dwh_eligible']
            for field in r['measurements'].values():
                raw=cells[field['source_column']-1];assert field['raw_value']==raw
                match=re.fullmatch(r'([+-]?\d+(?:[.,]\d+)?)([^\d.,/]*?)',raw.strip())
                expected=float(match[1].replace(',','.'))if match else None
                assert field['value']==expected
                counts['checked_cells']+=1
            counts['checked_events']+=1
    assert counts['checked_events']==manifest['counts']['spot_measurement_records']
    for doc in docs.values():doc.close()
    result={'status':'VERIFIED','manifest_sha256':sha(folder/'manifest.json'),'source_books':len(books),
            'table_mention_pages':len(mentions),'page_status_counts':dict(collections.Counter(p['status']for p in inv)),
            'counts':dict(counts),'verification':'Every retained cell compared to native PDF words and exact source date; all table1.4 mentions accounted for.',
            'dwh_or_kg_writes':False,'verifier_sha256':sha(__file__)}
    path=folder.with_name(folder.name+'-readback.json');data=json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2).encode('utf8')
    if path.exists():assert path.read_bytes()==data
    else:path.write_bytes(data)
    print(json.dumps(result))
if __name__=='__main__':main()
