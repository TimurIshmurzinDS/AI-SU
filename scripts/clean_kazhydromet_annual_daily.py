"""Inventory every annual PDF page and stage strictly decoded daily Q/H grids."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'));sys.path.insert(0,str(ROOT))
from src.facts.adapters.kazhydromet_annual_daily import VERSION,extract_page,extract_ordinal_registry
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');args=ap.parse_args()
    out=args.output.resolve()
    source_path=args.source_receipt.resolve();scope_path=args.scope_manifest.resolve()
    if not all(p.is_relative_to(ROOT)for p in (out,source_path,scope_path)):raise ValueError('Path outside workspace')
    out.mkdir(parents=True,exist_ok=False)
    sources=json.loads(source_path.read_text(encoding='utf-8'))['records']
    scope=json.loads(scope_path.read_text(encoding='utf-8'))
    stations,boundary,proofs=reviewed_stations(ROOT,[],scope_path)
    station_map={s['station_code']:s for s in stations}
    inventory=[];quarantine=[];page_counts=collections.Counter();record_counts=collections.Counter();books=[];registries=[];total=0
    with gzip.open(out/'daily-candidates.jsonl.gz','wt',encoding='utf-8') as sink:
        for source in sources:
            path=(ROOT/source['raw_path']).resolve()
            if not path.is_relative_to(ROOT):raise ValueError('Raw source path outside workspace')
            if sha(path)!=source['sha256']:raise ValueError('Raw source SHA mismatch')
            groups=collections.defaultdict(list);book_count=0
            with pymupdf.open(path)as doc:
                ordinal_registry=extract_ordinal_registry(doc,source['year'],source['sha256'])if source['year']<=2011 else {}
                registries.append({'year':source['year'],'source_sha256':source['sha256'],'mappings':ordinal_registry})
                for index,page in enumerate(doc):
                    text=page.get_text();headings=sorted(set(re.findall(r'таблица\s+(\d+\.\d+)[а-яa-z]?',text,re.I)))
                    item={'year':source['year'],'page':index+1,'source_sha256':source['sha256'],'source_url':source['url'],'table_mentions':headings,'native_text_chars':len(text),'status':'OTHER_PAGE_INVENTORIED'}
                    if any(t in ('1.2','1.3')for t in headings):
                        try:
                            result=extract_page(page,source['year'],ordinal_registry=ordinal_registry)
                            item.update(station_code=result['station_code'],parameter=result['parameter'],invalid_calendar_blank_cells=result['invalid_calendar_blank_cells'],status='GRID_DECODED')
                            if result['station_code']not in station_map:raise ValueError('STATION_NOT_IN_REVIEWED_SCOPE_REGISTRY')
                            groups[(result['station_code'],result['parameter'])].append((item,result))
                        except ValueError as exc:
                            item.update(status='QUARANTINED',reason=str(exc))
                            # Exact native page text, bound to the immutable PDF/page, makes
                            # conflicting printed years and unsupported layouts reviewable.
                            quarantine.append(dict(item,native_page_text=text))
                    inventory.append(item)
                for key,entries in groups.items():
                    if len(entries)!=1:
                        for item,_ in entries:item.update(status='QUARANTINED',reason='DUPLICATE_STATION_PARAMETER_PAGES');quarantine.append(dict(item))
                        continue
                    item,result=entries[0];item['status']='TYPED_SOURCE_CANDIDATES';station=station_map[key[0]]
                    for row in result['records']:
                        identity=f"{source['sha256']}:{item['page']}:{key[0]}:{key[1]}:{row['date']}"
                        record={**row,'candidate_id':'annual_'+hashlib.sha256(identity.encode()).hexdigest(),
                            'station_code':key[0],'canonical_entity_id':station['canonical_entity_id'],'parameter':key[1],'unit':result['unit'],
                            'source_year':source['year'],'source_page':item['page'],'source_table':result['table'],'source_url':source['url'],'source_sha256':source['sha256'],'source_asset_id':source['asset_id'],
                            'header_text':result['header_text'],'temporal_basis':result['temporal_basis'],'datum_basis':result['datum_basis'],
                            'station_identity_basis':result['station_identity_basis'],'station_identity_proof':result['station_identity_proof'],
                            'scope_id':scope['scope_id'],'boundary_sha256':boundary,'extractor_version':VERSION,'dwh_eligible':False,
                            'review_gate':'SOURCE_FLAGS_STATION_NOTES_AND_CROSS_ARCHIVE_CONFLICT_REVIEW_REQUIRED'}
                        sink.write(json.dumps(record,ensure_ascii=False,separators=(',',':'))+'\n');record_counts[row['status']]+=1;book_count+=1;total+=1
                books.append({'year':source['year'],'pages':len(doc),'typed_candidate_records':book_count,'raw_path':source['raw_path'],'source_url':source['url'],'sha256':source['sha256']})
            print(source['year'],book_count,flush=True)
    for item in inventory:page_counts[item['status']]+=1
    for name,data in [('page-table-inventory.json',inventory),('quarantine.json',quarantine),('source-books.json',books),('annual-ordinal-registry.json',registries)]:
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    artifacts=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}for p in sorted(out.iterdir())if p.is_file()]
    manifest={'status':'SOURCE_TYPED_STAGING_REQUIRES_REVIEW','scope_id':scope['scope_id'],'boundary_sha256':boundary,'extractor_version':VERSION,
        'source_receipt':{'path':source_path.relative_to(ROOT).as_posix(),'sha256':sha(source_path)},'registry_proofs':proofs,'book_count':len(books),'page_count':len(inventory),'page_status_counts':dict(page_counts),'candidate_records':total,'record_status_counts':dict(record_counts),'invalid_calendar_blank_cells_excluded':sum(x.get('invalid_calendar_blank_cells',0)for x in inventory if x['status']=='TYPED_SOURCE_CANDIDATES'),'quarantine_reason_counts':dict(collections.Counter(x['reason']for x in quarantine)),'artifacts':artifacts,
        'limitations':['Raw annual daily values are independently sourced from PDFs; overlap with public daily archive must be checked before loading.','No source flags discarded; uninterpreted source symbols remain null, never fabricated measured zero.','Local water levels are not absolute elevation.','Header notes and station-specific methodological qualifications remain review gates.','Unsupported daily layouts and non-daily table types are inventoried, not declared processed.','Table mentions include explanatory pages and are not a unique physical-table count.','Old annual ordinal station numbers are not silently treated as provider station IDs.','No DWH or GraphDB writes.']}
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'books':len(books),'pages':len(inventory),'candidates':total,'page_status':dict(page_counts)}))
if __name__=='__main__':main()
