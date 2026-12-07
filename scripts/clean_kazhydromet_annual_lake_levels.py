"""Immutable all-book inventory and source-qualified annual lake-level staging."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'));sys.path.insert(0,str(ROOT))
from src.facts.adapters.annual_lake_levels import VERSION,lake_registry,extract_page,canonical_site_status
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf8')
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path)
    ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    args=ap.parse_args();out=args.output.resolve()
    if not out.is_relative_to(ROOT):raise ValueError('Output outside project')
    out.mkdir(parents=True,exist_ok=False)
    sourcefile=args.source_receipt.resolve();scopefile=args.scope_manifest.resolve()
    if not sourcefile.is_relative_to(ROOT)or not scopefile.is_relative_to(ROOT):raise ValueError('Input outside project')
    sources=json.loads(sourcefile.read_text(encoding='utf8'))['records'];scope=json.loads(scopefile.read_text(encoding='utf8'))
    stations,boundary,proofs=reviewed_stations(ROOT,[],scopefile);stationmap={s['station_code']:s for s in stations}
    inventory=[];quarantine=[];registries=[];notes=[];books=[];counts=collections.Counter();seen=set()
    with gzip.open(out/'daily-candidates.jsonl.gz','wt',encoding='utf8')as mapped,gzip.open(out/'unmapped-source-candidates.jsonl.gz','wt',encoding='utf8')as unmapped:
        for source in sources:
            raw=(ROOT/source['raw_path']).resolve()
            if not raw.is_relative_to(ROOT):raise ValueError('Raw source outside project')
            assert sha(raw)==source['sha256'];year=source['year'];bookcounts=collections.Counter();pending=[]
            with pymupdf.open(raw)as doc:
                registry=lake_registry(doc,year,source['sha256']);registries.append({'year':year,'source_sha256':source['sha256'],'mappings':registry})
                for n,page in enumerate(doc,1):
                    text=page.get_text()
                    if not re.search(r'(?:таблиц[аеыу]|табл\.)\s+2\.3\b',text,re.I):continue
                    item={'source_year':year,'source_page':n,'source_sha256':source['sha256'],'source_url':source['url']}
                    try:
                        result=extract_page(page,year,registry);item.update(station_code=result['station_code'],invalid_calendar_blank_cells=result['invalid_calendar_blank_cells'])
                        pending.append((item,result))
                    except ValueError as exc:
                        item.update(status='QUARANTINED_OR_EXPLANATORY',reason=str(exc));quarantine.append({**item,'native_page_text':text})
                        if re.search(r'средни|наблюден|интерпол',text,re.I):
                            notes.append({**item,'native_page_text':text,'native_text_sha256':hashlib.sha256(text.encode()).hexdigest(),'classification':'BOOK_TEXT_NOT_AUTOMATIC_STATION_METHOD_ASSIGNMENT','mentions_interpolation':bool(re.search('интерпол',text,re.I)),'mentions_two_daily_observations':bool(re.search('двухсрочн',text,re.I))})
                    inventory.append(item)
                grouped=collections.Counter(r['station_code']for _,r in pending)
                for item,result in pending:
                    if grouped[result['station_code']]!=1:
                        item.update(status='QUARANTINED_OR_EXPLANATORY',reason='DUPLICATE_STATION_PAGES');quarantine.append(dict(item));continue
                    code=result['station_code'];provider=stationmap.get(code);site_status=canonical_site_status(result['station_identity_proof'],provider)
                    station=provider if site_status=='EXACT_CODE_WATERBODY_AND_SITE'else None
                    item['status']='CANONICAL_ID_VERIFIED_STAGING'if station else'UNMAPPED_PROVIDER_STATION_QUARANTINE'
                    item['canonical_identity_status']=site_status
                    sink=mapped if station else unmapped
                    for cell in result['records']:
                        identity=f"{source['sha256']}:{item['source_page']}:{code}:water_level:{cell['date']}";cid='annual_lake_'+hashlib.sha256(identity.encode()).hexdigest();assert cid not in seen;seen.add(cid)
                        record={**cell,**{k:v for k,v in result.items()if k not in ['records','invalid_calendar_blank_cells']},**item,
                                'cell_status':cell['status'],'status':item['status'],'candidate_id':cid,'canonical_entity_id':station['canonical_entity_id']if station else None,
                                'source_asset_id':source['asset_id'],'source_table':'2.3','scope_id':scope['scope_id'],'boundary_sha256':boundary,'extractor_version':VERSION,
                                'measurement_class':'SOURCE_REPORTED_DAILY_METHOD_UNREVIEWED','book_notes_key':source['sha256'],'dwh_eligible':False,
                                'source_typographic_flags_review_required':True}
                        sink.write(json.dumps(record,ensure_ascii=False,separators=(',',':'))+'\n');counts[item['status']]+=1;counts['cell:'+cell['status']]+=1;bookcounts[item['status']]+=1
                books.append({'year':year,'source_sha256':source['sha256'],'source_raw_path':source['raw_path'],'pdf_pages':len(doc),'records':dict(bookcounts),'registry_entries':len(registry)})
            print(year,dict(bookcounts),flush=True)
    for name,value in [('page-inventory.json',inventory),('quarantine.json',quarantine),('same-book-registries.json',registries),('book-methodology-notes.json',notes),('source-books.json',books)]:write(out/name,value)
    artifacts=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}for p in sorted(out.iterdir())if p.is_file()]
    manifest={'status':'REVIEW_GATED_SOURCE_STAGING_NO_DWH_WRITE','extractor_version':VERSION,'scope_id':scope['scope_id'],'boundary_sha256':boundary,
              'scope_manifest':{'path':scopefile.relative_to(ROOT).as_posix(),'sha256':sha(scopefile)},
              'source_receipt':{'path':sourcefile.relative_to(ROOT).as_posix(),'sha256':sha(sourcefile)},'canonical_registry_proofs':proofs,'books':len(books),'pdf_pages':sum(b['pdf_pages']for b in books),'candidate_page_mentions':len(inventory),
              'page_status_counts':dict(collections.Counter(p['status']for p in inventory)),'record_counts':dict(counts),'quarantine_reason_counts':dict(collections.Counter(p['reason']for p in quarantine)),
              'invalid_calendar_blank_cells_excluded':sum(p.get('invalid_calendar_blank_cells',0)for p in inventory if p['status']in ['CANONICAL_ID_VERIFIED_STAGING','UNMAPPED_PROVIDER_STATION_QUARANTINE']),
              'artifacts':artifacts,'limitations':['Exact same-PDF table2.1 identity and typography-normalized label only.','Missing canonical station remains null in separate source-candidate quarantine, never created automatically.','Centimetres relative to explicitly printed station zero; no absolute elevation conversion.','Daily observed versus interpolated classification remains review-gated; same-book notes retained without applying general language to every station.','Graphical underlining not exhaustively decoded; source PDF/page retained.','Other lake table types are outside this adapter.']}
    write(out/'manifest.json',manifest);print(json.dumps({'books':len(books),'counts':dict(counts),'pages':manifest['page_status_counts']}))
if __name__=='__main__':main()
