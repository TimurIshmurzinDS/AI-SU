"""Read-only independent native-header/cell-window audit of exact-header supplement."""
import argparse,collections,datetime,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'AI-For-Energy-parser')]
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry,normalized_label,parse_cell
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf8'))
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--folder',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();folder=a.folder.resolve();m=read(folder/'manifest.json');baseline=ROOT/m['baseline_manifest']['path'];bm=read(baseline)
    assert sha(baseline)==m['baseline_manifest']['sha256']
    before={p['path']:sha(ROOT/p['path'])for p in bm['artifacts']}
    assert all(before[p['path']]==p['sha256']for p in bm['artifacts'])
    for p in m['artifacts']+m['registry_proofs']:assert sha(ROOT/p['path'])==p['sha256']
    receipt=ROOT/m['source_receipt']['path'];assert sha(receipt)==m['source_receipt']['sha256'];sources=read(receipt)['records']
    baseline_keys=set()
    with gzip.open(baseline.parent/'daily-candidates.jsonl.gz','rt',encoding='utf8')as f:
        for line in f:
            r=json.loads(line);baseline_keys.add((r['source_sha256'],r['station_code'],r['parameter'],r['date']))
    prior=ROOT/m['prior_supplement_manifest']['path'];assert sha(prior)==m['prior_supplement_manifest']['sha256']
    for p in read(prior)['artifacts']:assert sha(ROOT/p['path'])==p['sha256'];before[p['path']]=p['sha256']
    with gzip.open(prior.parent/'daily-candidates.jsonl.gz','rt',encoding='utf8')as f:
        for line in f:
            r=json.loads(line);baseline_keys.add((r['source_sha256'],r['station_code'],r['parameter'],r['date']))
    extra=ROOT/m['extra_prior_manifest']['path'];assert sha(extra)==m['extra_prior_manifest']['sha256']
    for p in read(extra)['artifacts']:assert sha(ROOT/p['path'])==p['sha256'];before[p['path']]=p['sha256']
    with gzip.open(extra.parent/'daily-candidates.jsonl.gz','rt',encoding='utf8')as f:
        for line in f:
            r=json.loads(line);baseline_keys.add((r['source_sha256'],r['station_code'],r['parameter'],r['date']))
    pages=collections.defaultdict(list);ids=set();keys=set();counts=collections.Counter()
    with gzip.open(folder/'daily-candidates.jsonl.gz','rt',encoding='utf8')as f:
        for line in f:
            r=json.loads(line);key=(r['source_sha256'],r['station_code'],r['parameter'],r['date'])
            assert key not in baseline_keys and key not in keys;keys.add(key)
            expected='annual_'+hashlib.sha256(f"{r['source_sha256']}:{r['source_page']}:{r['station_code']}:{r['parameter']}:{r['date']}".encode()).hexdigest()
            assert expected==r['candidate_id'] and expected not in ids;ids.add(expected)
            assert datetime.date.fromisoformat(r['date']).year==r['source_year']
            assert r['unit']=={'water_level':'cm','discharge':'m3/s'}[r['parameter']]
            assert r['dwh_eligible']is False
            pages[(r['source_sha256'],r['source_page'])].append(r);counts[r['parameter']]+=1
    checked_pages=0
    for source in sources:
        if not any(k[0]==source['sha256']for k in pages):continue
        raw=ROOT/source['raw_path'];assert sha(raw)==source['sha256']
        with pymupdf.open(raw)as doc:
            registry=extract_ordinal_registry(doc,source['year'],source['sha256'])
            for (fingerprint,page_no),rows in pages.items():
                if fingerprint!=source['sha256']:continue
                page=doc[page_no-1];words=page.get_text('words');proof=rows[0]['station_identity_proof'];raised=proof['raised_marker_proof'];spans=raised['native_spans']
                native=page.get_text('dict')
                assert any(list(line['bbox'])==raised['native_line_bbox'] and json.loads(json.dumps([s for s in line['spans']if s['text'].strip()]))==spans for block in native['blocks']for line in block.get('lines',[]))
                main,marker,tail=spans[:3];ordinal=main['text'].strip().rstrip('.');assert ordinal==raised['ordinal'] and ordinal in registry
                exact=registry[ordinal];assert exact['station_code']==rows[0]['station_code'] and normalized_label(raised['label_raw'])==normalized_label(exact['station_label'])
                assert marker['text'].strip() in {'1','I','\u0399'} and marker['text'].strip()==raised['marker_raw']
                assert marker['flags']&1 and marker['size']<=.8*main['size'] and main['origin'][1]-marker['origin'][1]>=.2*main['size']
                assert abs(tail['origin'][1]-main['origin'][1])<=.15*main['size']
                definition=proof['marker_definition'];assert definition['source_sha256']==fingerprint and definition['parameter']==rows[0]['parameter']
                assert hashlib.sha256(doc[definition['source_page']-1].get_text().encode()).hexdigest()==definition['native_text_sha256']
                for row in rows:
                    left,lower,right,upper=row['cell_bbox'];y=upper-10;tolerance=y-lower
                    selected=sorted((w for w in words if abs(w[1]-y)<=tolerance+.0002 and left-.0002<=(w[0]+w[2])/2<right-.0002),key=lambda w:w[0])
                    raw_cell=' '.join(w[4]for w in selected);assert raw_cell==row['raw_value'],(page_no,row['date'],raw_cell,row['raw_value'])
                    parsed=parse_cell(raw_cell)
                    for field in ['value','status','flags']:assert row[field]==parsed[field]
                start=datetime.date(source['year'],1,1);end=datetime.date(source['year']+1,1,1)
                assert {r['date']for r in rows}=={(start+datetime.timedelta(days=n)).isoformat()for n in range((end-start).days)}
                checked_pages+=1
    assert len(ids)==m['counts']['records']and checked_pages==m['page_status_counts']['RECOVERED_SOURCE_GRID']
    assert before=={p:sha(ROOT/p)for p in before}
    result={'status':'INDEPENDENT_SPAN_AND_CELL_WINDOW_READBACK_VERIFIED','manifest_sha256':sha(folder/'manifest.json'),'records':len(ids),'recovered_pages':checked_pages,'parameter_counts':dict(counts),'baseline_overlap':0,'baseline_all_artifact_bytes_preserved':True,'all_candidate_ids_unique_and_recomputed':True,'all_dates_calendar_valid':True,'all_units_checked':True,'geometry_proof':'Every native marker span re-found in source PDF; raised smaller flagged marker, exact ordinal and same-book label/code checked independently. Source legend SHA verified, raw marker retained.','cell_proof':'All raw cells independently read from stored PDF word-coordinate windows, then numeric/null/flag values compared.','limits':['Published I marker points to section notes; this does not prove uniform daily accuracy.','Source scientific validity and cross-archive conflicts still require review.','No DWH/KG writes.']}
    with a.output.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
if __name__=='__main__':main()
