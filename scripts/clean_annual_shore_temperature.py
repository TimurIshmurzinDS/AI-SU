"""All-book native shore-temperature staging with exact same-book lake identities."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'));sys.path.insert(0,str(ROOT))
from src.facts.adapters.annual_shore_temperature import VERSION,extract_page,shore_site_status
from src.facts.adapters.annual_lake_levels import lake_registry,canonical_site_status
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding='utf-8')
def checked_aliases(path):
    data=json.loads(path.read_text(encoding='utf-8'))
    if data['status']!='SOURCE_REVIEWED_EXACT_ALIAS_NO_FUZZY_MATCH':raise ValueError('Unreviewed alias')
    for item in data['aliases']:
        if (item['source_token'],item['canonical_token'])!=('Балкаш','Балхаш') or not item['does_not_authorize_site_epoch_merge']:raise ValueError('Unsupported alias')
        if sha(ROOT/item['source_image_path'])!=item['source_image_sha256']:raise ValueError('Alias image proof mismatch')
    proof=data['canonical_alias_readback']
    if sha(ROOT/proof['path'])!=proof['sha256']:raise ValueError('Alias readback mismatch')
    return data['aliases']

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',required=True,type=Path)
    ap.add_argument('--reviewed-aliases',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/reviewed-waterbody-aliases.json');ap.add_argument('--source-receipt',type=Path,default=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json')
    ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');a=ap.parse_args();out=a.output.resolve()
    if not out.is_relative_to(ROOT):raise ValueError('Output outside workspace')
    out.mkdir(parents=True,exist_ok=False)
    aliases=checked_aliases(a.reviewed_aliases)
    sources=json.loads(a.source_receipt.read_text(encoding='utf-8'))['records'];scope=json.loads(a.scope_manifest.read_text(encoding='utf-8'))
    stations,boundary,proofs=reviewed_stations(ROOT,[],a.scope_manifest);providers={s['station_code']:s for s in stations}
    inventory=[];bad=[];books=[];notes=[];evidence=[];registries=[];counts=collections.Counter();seen=set()
    with gzip.open(out/'shore-temperature-candidates.jsonl.gz','wt',encoding='utf-8') as sink,gzip.open(out/'identity-quarantine.jsonl.gz','wt',encoding='utf-8') as unresolved:
        for source in sources:
            path=(ROOT/source['raw_path']).resolve()
            if not path.is_relative_to(ROOT) or sha(path)!=source['sha256']:raise ValueError('Raw source proof mismatch')
            count=0
            with pymupdf.open(path) as doc:
                registry=lake_registry(doc,source['year'],source['sha256']);registries.append({'publication_year':source['year'],'source_sha256':source['sha256'],'registry':registry})
                families={}
                for proofindex,proofpage in enumerate(doc):
                    header=proofpage.get_text()[:300];family=re.search(r'таблица\s+(2\.[56])\b',header,re.I)
                    if family and re.search(r'температура\s+воды\s+у\s+берега',header,re.I):
                        families.setdefault(family[1],{'source_table':family[1],'publication_year':source['year'],'source_page':proofindex+1,'source_sha256':source['sha256'],'native_header_text':header})
                for index,page in enumerate(doc):
                    text=page.get_text()
                    if not re.search(r'таблиц[аеи]\s+2\.[56]\b',text[:300],re.I):continue
                    item={'publication_year':source['year'],'source_page':index+1,'source_url':source['url'],'source_sha256':source['sha256'],'source_path':source['raw_path']}
                    try:
                        family=re.search(r'таблица\s+(2\.[56])\b',text[:300],re.I)
                        blocks,quarantine=extract_page(page,source['year'],registry,table_family_proof=families.get(family[1]) if family else None,aliases=aliases);bad.extend(dict(item,**q)for q in quarantine)
                        for block in blocks:
                            code=block['station_code'];provider=providers.get(code);status=shore_site_status(block['identity_proof']['registry'],provider,aliases)
                            canonical=provider['canonical_entity_id'] if status=='EXACT_CODE_WATERBODY_AND_SITE' else None
                            evidence.append(dict(item,**{k:v for k,v in block.items()if k not in ['records','publication_year']},canonical_identity_status=status))
                            for row in block['records']:
                                key=(source['sha256'],code,block['source_section_label'],row['period_start'],row['temporal_grain'])
                                if key in seen:raise RuntimeError('DUPLICATE_SOURCE_STATION_PERIOD_REQUIRES_RECONCILIATION')
                                seen.add(key)
                                record=dict(row,**item,station_code=code,canonical_entity_id=canonical,canonical_identity_status=status,parameter='shore_water_temperature',unit='degC',source_table=block['source_table'],source_section_label=block['source_section_label'],data_year=block['data_year'],printed_header_year=block['printed_header_year'],table_family_proof=block['table_family_proof'],identity_proof=block['identity_proof'],scope_id=scope['scope_id'],boundary_sha256=boundary,dwh_eligible=False,source_notes_key=source['sha256'],candidate_id=hashlib.sha256(json.dumps(key).encode()).hexdigest())
                                (sink if canonical else unresolved).write(json.dumps(record,ensure_ascii=False)+'\n');counts['mapped'if canonical else'site_identity_quarantine']+=1;counts['cell:'+row['status']]+=1;counts['grain:'+row['temporal_grain']]+=1;counts['table:'+block['source_table']]+=1;count+=1
                        inventory.append(dict(item,status='INSPECTED',decoded_blocks=len(blocks),quarantined_blocks=len(quarantine)))
                    except ValueError as exc:
                        bad.append(dict(item,reason=str(exc),native_page_text=text));inventory.append(dict(item,status='QUARANTINED_OR_OTHER_TABLE',reason=str(exc)))
                        if re.search(r'температур',text[:500],re.I):notes.append(dict(item,native_page_text=text,native_text_sha256=hashlib.sha256(text.encode()).hexdigest(),classification='SOURCE_NOTES_NOT_AUTOMATIC_CELL_METHOD_ASSIGNMENT'))
            books.append(dict(source,typed_source_cells=count));print(source['year'],count,flush=True)
    for name,data in [('source-books.json',books),('page-inventory.json',inventory),('quarantine.json',bad),('book-methodology-notes.json',notes),('native-block-evidence.json',evidence),('same-book-registries.json',registries)]:write(out/name,data)
    artifacts=[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p),'bytes':p.stat().st_size}for p in out.iterdir()]
    dependencies=[Path(__file__)]+[ROOT/'AI-For-Energy-parser/src/facts/adapters'/name for name in ['annual_shore_temperature.py','annual_lake_levels.py','annual_ice_snow.py','annual_water_temperature.py','kazhydromet_annual_daily.py']]
    manifest={'status':'REVIEW_GATED_SOURCE_STAGING_NO_DWH_WRITES','version':VERSION,'reviewed_aliases':{'path':str(a.reviewed_aliases),'sha256':sha(a.reviewed_aliases)},'books':len(books),'record_counts':dict(counts),'quarantine_reasons':dict(collections.Counter(x['reason']for x in bad)),'scope_id':scope['scope_id'],'boundary_sha256':boundary,'scope_manifest':{'path':str(a.scope_manifest),'sha256':sha(a.scope_manifest)},'source_receipt':{'path':str(a.source_receipt),'sha256':sha(a.source_receipt)},'registry_proofs':proofs,'artifacts':artifacts,'code_proofs':[{'path':str(p),'sha256':sha(p)}for p in dependencies],'limitations':['Exact same-PDF lake ordinal and label, no fuzzy identity joins.','Canonical site conflict14911 remains NULL; source-qualified values retained separately.','Publication year and explicitly printed data year kept separate; ambiguous years quarantined.','Daily,decadal,monthly source means remain distinct; no recomputation.','Annual maximum and threshold crossing dates retained native-only.','Source blanks are not zero; flags/methodology remain review gates.']}
    write(out/'manifest.json',manifest);print(json.dumps({'counts':dict(counts),'quarantine':manifest['quarantine_reasons']}))
if __name__=='__main__':main()
