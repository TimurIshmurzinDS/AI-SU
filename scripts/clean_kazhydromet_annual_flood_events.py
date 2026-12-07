"""Inventory all supplied annual books and stage source flood-event rows."""
import argparse,collections,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'AI-For-Energy-parser')]
from src.facts.adapters.annual_flood_events import extract_page,VERSION
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');a=ap.parse_args()
    out=a.output.resolve();assert out.is_relative_to(ROOT);out.mkdir(exist_ok=False,parents=True)
    sources=json.loads(a.source_receipt.read_text(encoding='utf8'))['records'];scope=json.loads(a.scope_manifest.read_text(encoding='utf8'));inventory=[];books=[];count=0
    with(out/'source-events.jsonl').open('x',encoding='utf8')as sink:
        for s in sources:
            assert sha(ROOT/s['raw_path'])==s['sha256'];n=0
            with pymupdf.open(ROOT/s['raw_path'])as doc:
                registry=extract_ordinal_registry(doc,s['year'],s['sha256'])
                for page_no,page in enumerate(doc,1):
                    text=page.get_text()
                    if not re.search(r'(?:половодье\s+и\s+дождевом\s+паводке|Таблица\s+1\.10\b)',text[:600],re.I):continue
                    inv={'source_year':s['year'],'source_page':page_no,'source_sha256':s['sha256'],'native_page_text':text,'native_text_sha256':hashlib.sha256(text.encode()).hexdigest()}
                    try:
                        rows=extract_page(page,s['year'],registry)
                        for i,r in enumerate(rows):
                            r.update(source_page=page_no,source_sha256=s['sha256'],source_url=s['url'],source_asset_id=s['asset_id'],scope_id=scope['scope_id'],scope_membership_review_required=True,extractor_version=VERSION,candidate_id=f'annual_flood_{s["sha256"]}_{page_no}_{i}')
                            sink.write(json.dumps(r,ensure_ascii=False)+'\n')
                        inv.update(status='TYPED_SOURCE_EVENT_STAGING',records=len(rows));n+=len(rows)
                    except ValueError as e:inv.update(status='QUARANTINED_OR_CONTEXT',reason=str(e))
                    inventory.append(inv)
            books.append({'year':s['year'],'source_sha256':s['sha256'],'records':n});count+=n;print(s['year'],n,flush=True)
    for name,data in [('page-inventory.json',inventory),('source-books.json',books)]:
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    m={'status':'SOURCE_STAGING_NOT_DWH_READY','extractor_version':VERSION,'books':len(books),'records':count,'source_receipt':{'path':a.source_receipt.resolve().relative_to(ROOT).as_posix(),'sha256':sha(a.source_receipt)},'quarantine_reason_counts':dict(collections.Counter(r['reason']for r in inventory if'reason'in r)),'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)}for p in out.iterdir()],'limitations':['Source dates remain raw expressions; no invented timestamps.','Instantaneous event maximum is not a daily mean discharge.','Source symbols remain uninterpreted unless exact same-book legend reviewed.','Canonical and scope membership remain review required; no DWH writes.']}
    (out/'manifest.json').write_text(json.dumps(m,indent=2),encoding='utf8')
if __name__=='__main__':main()
