"""Inventory and stage published annual table2.5 without synthesizing waterbody means."""
import argparse,collections,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'AI-For-Energy-parser'),str(ROOT)]
from src.facts.adapters.annual_lake_mean_levels import VERSION,extract_page
from src.facts.adapters.annual_lake_levels import lake_registry
from src.facts.adapters.kazhydromet_annual_daily import normalized_label
from scripts.basin_analysis_scope import load_analysis_scope
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    args=ap.parse_args();out=args.output.resolve();sourcepath=args.source_receipt.resolve();scopepath=args.scope_manifest.resolve()
    if not all(p.is_relative_to(ROOT)for p in [out,sourcepath,scopepath]):raise ValueError('Path outside project')
    scope=load_analysis_scope(scopepath,root=ROOT);sources=json.loads(sourcepath.read_text(encoding='utf8'))['records'];out.mkdir(parents=True,exist_ok=False)
    inventory=[];quarantine=[];notes=[];books=[];counts=collections.Counter();identities=set()
    with (out/'source-candidates.jsonl').open('x',encoding='utf8')as sink:
        for source in sources:
            raw=(ROOT/source['raw_path']).resolve();assert raw.is_relative_to(ROOT) and sha(raw)==source['sha256'];year=source['year'];nrecords=0
            with pymupdf.open(raw)as doc:
                registry=lake_registry(doc,year,source['sha256']);bylabel=collections.defaultdict(list)
                for item in registry.values():
                    parts=re.split(r'\s+[–—-]\s+',item['station_label'],maxsplit=1)
                    if len(parts)==2:bylabel[normalized_label(parts[0])].append(item)
                for n,page in enumerate(doc,1):
                    text=page.get_text()
                    if not re.search(r'(?:таблиц[аеуы]|табл\.)\s+2\.[45]\b',text,re.I):continue
                    inv={'source_year':year,'source_page':n,'source_sha256':source['sha256'],'source_url':source['url']}
                    try:
                        records=extract_page(page,year);inv.update(status='SOURCE_TYPED_CANONICAL_REVIEW_REQUIRED',records=len(records))
                        pagekeys=[(source['sha256'],r['source_waterbody_label'],r['sector_label'],r['statistic'],r['date'],r['period_start'])for r in records]
                        if len(set(pagekeys))!=len(pagekeys) or any(k in identities for k in pagekeys):raise ValueError('DUPLICATE_SOURCE_WATERBODY_PERIOD_ACROSS_PAGES')
                        for row in records:
                            proof=bylabel.get(normalized_label(row['source_waterbody_label']),[]);codes={p['waterbody_source_code']for p in proof}
                            code=next(iter(codes))if len(codes)==1 else None
                            key=(source['sha256'],row['source_waterbody_label'],row['sector_label'],row['statistic'],row['date'],row['period_start'])
                            if key in identities:raise ValueError('DUPLICATE_SOURCE_WATERBODY_PERIOD_ACROSS_PAGES')
                            identities.add(key)
                            record={**row,**{k:v for k,v in inv.items()if k not in ('status','records')},'source_asset_id':source['asset_id'],
                                    'candidate_id':'annual_lake_mean_'+hashlib.sha256(json.dumps(key,ensure_ascii=False).encode()).hexdigest(),
                                    'waterbody_source_code':code,'waterbody_identity_source_proofs':proof if code else [],'canonical_entity_id':None,
                                    'canonical_identity_status':'WATERBODY_CANONICAL_LINK_REVIEW_REQUIRED','source_identity_status':'SAME_BOOK_WATERBODY_CODE_CONFIRMED'if code else'WATERBODY_SOURCE_CODE_UNRESOLVED',
                                    'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'extractor_version':VERSION,
                                    'book_notes_key':source['sha256'],'dwh_eligible':False,'station_id':None,'scope_membership_review_required':True}
                            sink.write(json.dumps(record,ensure_ascii=False,separators=(',',':'))+'\n');nrecords+=1;counts[row['statistic']]+=1;counts['cell:'+row['status']]+=1
                    except ValueError as exc:
                        inv.update(status='QUARANTINED_OR_EXPLANATORY',reason=str(exc));quarantine.append({**inv,'native_page_text':text})
                        notes.append({**inv,'native_page_text':text,'native_text_sha256':hashlib.sha256(text.encode()).hexdigest(),'classification':'SOURCE_CONTEXT_REQUIRES_REVIEW'})
                    inventory.append(inv)
                books.append({'year':year,'pdf_pages':len(doc),'source_sha256':source['sha256'],'raw_path':source['raw_path'],'candidate_records':nrecords})
            print(year,nrecords,flush=True)
    for name,data in [('page-inventory.json',inventory),('quarantine.json',quarantine),('book-methodology-notes.json',notes),('source-books.json',books)]:write(out/name,data)
    artifacts=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}for p in out.iterdir()if p.is_file()]
    manifest={'status':'SOURCE_PUBLISHED_STATISTICS_STAGING_NOT_DWH_READY','extractor_version':VERSION,'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'books':len(books),'candidate_records':sum(b['candidate_records']for b in books),'record_counts':dict(counts),'page_status_counts':dict(collections.Counter(p['status']for p in inventory)),'quarantine_reason_counts':dict(collections.Counter(p['reason']for p in quarantine)),
              'source_receipt':{'path':sourcepath.relative_to(ROOT).as_posix(),'sha256':sha(sourcepath)},'scope_manifest':{'path':scopepath.relative_to(ROOT).as_posix(),'sha256':sha(scopepath)},'artifacts':artifacts,
              'limitations':['Published values are transcribed, never recomputed from station levels.','MONTHLY_MEAN, MONTH_START and YEAR_END are distinct statistical identities.','Whole-waterbody and sector values are not pooled.','Unit m in explicit Baltic datum; never local-post cm.','Canonical waterbody identity remains null until independently proven; never substitutes a station ID.','Source notes and possible method changes require review; no DWH/KG writes.']}
    write(out/'manifest.json',manifest);print(json.dumps({'books':len(books),'records':manifest['candidate_records'],'counts':dict(counts)}))
if __name__=='__main__':main()
