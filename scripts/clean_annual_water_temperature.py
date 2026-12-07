"""Inventory all24 immutable annual PDFs and clean only native table1.7."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'));sys.path.insert(0,str(ROOT))
from src.facts.adapters.annual_water_temperature import extract_page,VERSION
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    a=ap.parse_args()
    out=a.output.resolve()
    if not out.is_relative_to(ROOT):raise ValueError('Outside workspace')
    out.mkdir(parents=True,exist_ok=False)
    receipt=a.source_receipt.resolve()
    sources=json.loads(receipt.read_text(encoding='utf-8'))['records']
    scope_manifest=a.scope_manifest.resolve()
    scope_id=json.loads(scope_manifest.read_text(encoding='utf-8'))['scope_id']
    stations,boundary,proofs=reviewed_stations(ROOT,[],scope_manifest)
    registry={s['station_code']:s for s in stations};inventory=[];quarantine=[];books=[];counts=collections.Counter();grains=collections.Counter();notes=[]
    with gzip.open(out/'temperature-candidates.jsonl.gz','wt',encoding='utf-8') as sink:
        for source in sources:
            path=ROOT/source['raw_path']
            if sha(path)!=source['sha256']:raise ValueError('Changed PDF')
            pagecount=0;typed=0;seen=set()
            with pymupdf.open(path) as doc:
                ordinal=extract_ordinal_registry(doc,source['year'],source['sha256'])
                for i,page in enumerate(doc):
                    text=page.get_text()
                    if not re.search(r'таблица\s+1\.7\b',text[:250],re.I):continue
                    item={'year':source['year'],'page':i+1,'source_sha256':source['sha256'],'source_url':source['url']};pagecount+=1
                    try:
                        blocks,bad=extract_page(page,source['year'],ordinal)
                        for failure in bad:quarantine.append(dict(item,**failure))
                        for block in blocks:
                            code=block['station_code']
                            if code not in registry:
                                quarantine.append(dict(item,reason='STATION_NOT_IN_REVIEWED_SCOPE',**block));continue
                            keys=[(code,r['temporal_grain'],r['period_start'])for r in block['records']]
                            if any(k in seen for k in keys):
                                # Fail the publication, rather than choose the first source block.
                                raise RuntimeError('DUPLICATE_STATION_PERIOD_BLOCK_REQUIRES_RECONCILIATION')
                            seen.update(keys)
                            notes.append(dict(item,station_code=code,identity_proof=block['identity_proof'],source_block_label=block['source_block_label'],native_block_text=block['native_block_text'],untyped_fields='Annual maximum and threshold crossing dates remain preserved source text, not typed observations.'))
                            for row in block['records']:
                                record=dict(row,station_code=code,canonical_entity_id=registry[code]['canonical_entity_id'],parameter='water_temperature',unit='degC',source_table='1.7',source_page=i+1,source_year=source['year'],source_url=source['url'],source_sha256=source['sha256'],source_path=source['raw_path'],identity_proof=block['identity_proof'],source_block_label=block['source_block_label'],scope_id=scope_id,boundary_sha256=boundary,dwh_eligible=False,review_gate='SOURCE_FLAGS_AND_STATION_NOTES_REVIEW_REQUIRED')
                                record['candidate_id']=hashlib.sha256(json.dumps([source['sha256'],i+1,code,row['temporal_grain'],row['period_start']]).encode()).hexdigest()
                                sink.write(json.dumps(record,ensure_ascii=False)+'\n');typed+=1;counts[row['status']]+=1;grains[row['temporal_grain']]+=1
                        inventory.append(dict(item,status='INSPECTED',typed_blocks=len(blocks),quarantined_blocks=len(bad)))
                    except ValueError as exc:
                        quarantine.append(dict(item,reason=str(exc),native_page_text=text));inventory.append(dict(item,status='QUARANTINED',reason=str(exc)))
            books.append(dict(source,table17_pages=pagecount,typed_records=typed));print(source['year'],typed,flush=True)
    for name,obj in [('source-books.json',books),('page-inventory.json',inventory),('quarantine.json',quarantine),('native-block-evidence.json',notes)]:
        (out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
    artifacts=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}for p in out.iterdir()]
    manifest={'status':'TYPED_CANDIDATES_WITH_EXPLICIT_QUARANTINE','adapter_version':VERSION,'book_count':len(books),'candidate_records':sum(counts.values()),'status_counts':dict(counts),'grain_counts':dict(grains),'quarantine_reasons':dict(collections.Counter(x['reason']for x in quarantine)),'registry_proofs':proofs,'boundary_sha256':boundary,'artifacts':artifacts,'source_receipt_sha256':sha(receipt),'kernel_sha256':sha(ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_water_temperature.py'),'dwh_or_graph_writes':False,'limitations':['Table1.7 means only; annual extremes/crossing dates remain source text.','Blank source temperature is not zero; observations may stop under ice.','Printed block-year conflicts quarantined; no reassignment to archive year.','Station notes and flags preserved; staging is not automatically load-eligible.']}
    manifest.update(runner_sha256=sha(__file__),source_receipt_path=receipt.as_posix(),scope_manifest={'path':scope_manifest.as_posix(),'sha256':sha(scope_manifest)},scope_id=scope_id)
    (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest))
if __name__=='__main__':main()
