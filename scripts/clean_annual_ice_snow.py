"""Immutable source-qualified river/shore ice and snow staging, no DWH writes."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'));sys.path.insert(0,str(ROOT))
from src.facts.adapters.annual_ice_snow import VERSION,extract_page
from src.facts.adapters.annual_lake_levels import lake_registry,canonical_site_status
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path)
    ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');a=ap.parse_args()
    out=a.output.resolve()
    if not out.is_relative_to(ROOT):raise ValueError('Outside workspace')
    out.mkdir(parents=True,exist_ok=False)
    sources=json.loads(a.source_receipt.read_text(encoding='utf-8'))['records'];scope=json.loads(a.scope_manifest.read_text(encoding='utf-8'))
    stations,boundary,proofs=reviewed_stations(ROOT,[],a.scope_manifest);providers={s['station_code']:s for s in stations}
    inventory=[];bad=[];books=[];notes=[];evidence=[];registries=[];counts=collections.Counter();seen=set()
    with gzip.open(out/'ice-snow-candidates.jsonl.gz','wt',encoding='utf-8') as sink,gzip.open(out/'identity-quarantine.jsonl.gz','wt',encoding='utf-8') as unresolved:
        for source in sources:
            path=(ROOT/source['raw_path']).resolve()
            if not path.is_relative_to(ROOT) or sha(path)!=source['sha256']:raise ValueError('Raw source proof mismatch')
            count=0
            with pymupdf.open(path) as doc:
                river=extract_ordinal_registry(doc,source['year'],source['sha256']);lake=lake_registry(doc,source['year'],source['sha256'])
                registries.append({'source_year':source['year'],'source_sha256':source['sha256'],'river':river,'lake':lake})
                for index,page in enumerate(doc):
                    text=page.get_text()
                    if not re.search(r'таблиц[аеи]\s+(1\.8|1\.13|2\.11|2\.9)\b',text[:300],re.I):continue
                    item={'source_year':source['year'],'source_page':index+1,'source_url':source['url'],'source_sha256':source['sha256'],'source_path':source['raw_path']}
                    try:
                        blocks,quarantine=extract_page(page,source['year'],river,lake)
                        bad.extend(dict(item,**q)for q in quarantine)
                        for blockno,block in enumerate(blocks):
                            code=block['station_code'];provider=providers.get(code)
                            if block['source_table'] in ['1.8','1.13']:status='EXACT_PROVIDER_CODE_REVIEWED_SCOPE' if provider else 'UNMAPPED_PROVIDER_STATION'
                            else:status=canonical_site_status(block['identity_proof']['registry'],provider)
                            canonical=provider['canonical_entity_id'] if status in ['EXACT_PROVIDER_CODE_REVIEWED_SCOPE','EXACT_CODE_WATERBODY_AND_SITE'] else None
                            evidence.append(dict(item,**{k:v for k,v in block.items() if k!='records'},canonical_identity_status=status))
                            for row in block['records']:
                                key=(source['sha256'],index+1,block['source_section_label'],row['parameter'],row['source_month'],row['source_nominal_day'])
                                if key in seen:raise RuntimeError('DUPLICATE_SOURCE_SECTION_CELL')
                                seen.add(key)
                                record=dict(row,**item,station_code=code,canonical_entity_id=canonical,canonical_identity_status=status,source_table=block['source_table'],source_section_label=block['source_section_label'],identity_proof=block['identity_proof'],scope_id=scope['scope_id'],boundary_sha256=boundary,dwh_eligible=False,source_methodology_review_required=True,source_notes_key=source['sha256'],candidate_id=hashlib.sha256(json.dumps(key).encode()).hexdigest())
                                (sink if canonical else unresolved).write(json.dumps(record,ensure_ascii=False)+'\n');counts['mapped' if canonical else 'identity_quarantine']+=1;counts['cell:'+row['status']]+=1;counts['table:'+block['source_table']]+=1;count+=1
                        inventory.append(dict(item,status='INSPECTED',decoded_blocks=len(blocks),quarantined_blocks=len(quarantine)))
                    except ValueError as exc:
                        bad.append(dict(item,reason=str(exc),native_page_text=text));inventory.append(dict(item,status='QUARANTINED_OR_METHODOLOGY',reason=str(exc)))
                        if re.search(r'наблюден|сантиметр|измерен',text,re.I):notes.append(dict(item,native_page_text=text,native_text_sha256=hashlib.sha256(text.encode()).hexdigest(),classification='SOURCE_METHODOLOGY_NOT_AUTOMATIC_PER_CELL_ASSIGNMENT'))
            books.append(dict(source,typed_source_cells=count));print(source['year'],count,flush=True)
    for name,data in [('source-books.json',books),('page-inventory.json',inventory),('quarantine.json',bad),('book-methodology-notes.json',notes),('native-block-evidence.json',evidence),('same-book-registries.json',registries)]:write(out/name,data)
    artifacts=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}for p in out.iterdir()]
    dependencies=[Path(__file__),ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_ice_snow.py',ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_lake_levels.py',ROOT/'AI-For-Energy-parser/src/facts/adapters/annual_water_temperature.py',ROOT/'AI-For-Energy-parser/src/facts/adapters/kazhydromet_annual_daily.py']
    manifest={'status':'REVIEW_GATED_SOURCE_STAGING_NO_DWH_WRITES','version':VERSION,'books':len(books),'record_counts':dict(counts),'quarantine_reasons':dict(collections.Counter(x['reason']for x in bad)),'scope_id':scope['scope_id'],'boundary_sha256':boundary,'scope_manifest':{'path':str(a.scope_manifest),'sha256':sha(a.scope_manifest)},'source_receipt':{'path':str(a.source_receipt),'sha256':sha(a.source_receipt)},'registry_proofs':proofs,'artifacts':artifacts,'code_proofs':[{'path':str(p),'sha256':sha(p)}for p in dependencies],'limitations':['Source nominal5/10/15/20/25/LAST_DAY slots are not exact observation dates; nearest-slot assignment can occur.','Season month-year mapping unresolved: observation_date remains null.','Zero snow may represent censored trace depth; never interpreted as absence.','Blank source cells and dashes are distinct and not synthesized zero.','Measurement sections retained; repeated shore/offshore sections never collapsed.','Annual maxima remain native text, not typed annual summaries.','Unresolved canonical sites remain separate identity quarantine, including14911 site conflict.']}
    write(out/'manifest.json',manifest);print(json.dumps({'counts':dict(counts),'quarantine':manifest['quarantine_reasons']}))
if __name__=='__main__':main()
