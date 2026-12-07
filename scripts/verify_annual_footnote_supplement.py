"""Read-only independent PDF span/cell-window audit of ordinal-footnote supplements."""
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
                page=doc[page_no-1];words=page.get_text('words');native=page.get_text('dict');proof=rows[0]['station_identity_proof'];typo=proof['typographic_ordinal_proof'];spans=typo['native_spans']
                assert any(list(line['bbox'])==typo['line_bbox']and json.loads(json.dumps([s for s in line['spans']if s['text'].strip()]))==spans for block in native['blocks']for line in block.get('lines',[]))
                main,marker,tail=spans[:3];ordinal=main['text'].strip();note=marker['text'].strip();suffix=''.join(s['text']for s in spans[2:])
                assert re.fullmatch(r'\d{1,3}',ordinal) and re.fullmatch(r'[1-9]',note)
                assert ordinal+note==typo['native_ordinal_text']and ordinal+note not in registry
                assert typo['registry_ordinal']==ordinal and suffix.startswith('.')
                exact=registry[ordinal];assert exact['source_year']==source['year']and exact['source_sha256']==fingerprint
                assert exact['station_code']==rows[0]['station_code']and normalized_label(suffix[1:])==normalized_label(exact['station_label'])
                size=main['size'];assert marker['flags']&1 and marker['size']<=.8*size and main['origin'][1]-marker['origin'][1]>=.2*size
                assert abs(tail['origin'][1]-main['origin'][1])<=.15*size
                assert -.5<=marker['bbox'][0]-main['bbox'][2]<=2 and -.5<=tail['bbox'][0]-marker['bbox'][2]<=2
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
    result={'status':'INDEPENDENT_SPAN_AND_CELL_WINDOW_READBACK_VERIFIED','manifest_sha256':sha(folder/'manifest.json'),'records':len(ids),'recovered_pages':checked_pages,'parameter_counts':dict(counts),'baseline_overlap':0,'baseline_all_artifact_bytes_preserved':True,'all_candidate_ids_unique_and_recomputed':True,'all_dates_calendar_valid':True,'all_units_checked':True,'geometry_proof':'Every native span sequence re-found in original PDF; smaller raised flagged marker, adjacency and exact same-book label/code rechecked.','cell_proof':'All raw cells independently read from stored PDF word-coordinate windows, then numeric/null/flag values compared.','limits':['Footnote meaning remains uninterpreted.','Source scientific validity and cross-archive conflicts still require review.','No DWH/KG writes.']}
    with a.output.open('x',encoding='utf8')as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
if __name__=='__main__':main()
