"""Fresh PDF readback, source-token accounting and conservative identity audit."""
import argparse,collections,hashlib,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'AI-For-Energy-parser')]
from src.facts.adapters.annual_flood_events import extract_page as flood
from src.facts.adapters.annual_lake_phenology import extract_page as lake
from src.facts.adapters.annual_river_phenology import extract_page as river
from src.facts.adapters.annual_lake_levels import lake_registry
from src.facts.adapters.kazhydromet_annual_daily import extract_ordinal_registry,normalized_label
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf8'))
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();base=ROOT/'output/cleaning-20261119/annual'
    receipt=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet/annual-parser-receipt.json';sources=read(receipt)['records'];reports=[]
    for folder,filename,parser,pattern in [('flood-events-v3','source-events.jsonl',flood,r'(?:половодье\s+и\s+дождевом\s+паводке|Таблица\s+1\.10\b)'),('lake-phenology-v2','source-phenology.jsonl',lake,r'Таблица\s+2\.(?:8|10)\b'),('river-phenology-v2','source-phenology.jsonl',river,r'Таблица\s+1\.9\b')]:
        directory=base/folder;m=read(directory/'manifest.json')
        for artifact in m['artifacts']:assert sha(ROOT/artifact['path'])==artifact['sha256']
        saved=collections.defaultdict(list)
        for row in map(json.loads,(directory/filename).read_text(encoding='utf8').splitlines()):saved[(row['source_sha256'],row['source_page'])].append(row)
        inventory={(r['source_sha256'],r['source_page']):r for r in read(directory/'page-inventory.json')};seen=set();rows_checked=cells_checked=0;year_inventory=[]
        for source in sources:
            raw=ROOT/source['raw_path'];assert sha(raw)==source['sha256'];year=source['year'];accepted=quarantined=mentions=0
            with pymupdf.open(raw)as doc:
                registry=extract_ordinal_registry(doc,year,source['sha256'])if parser is flood else(lake_registry(doc,year,source['sha256'])if parser is lake else None)
                for number,page in enumerate(doc,1):
                    text=page.get_text()
                    if not re.search(pattern,text[:600],re.I):continue
                    key=(source['sha256'],number);assert key in inventory;seen.add(key);mentions+=1;inv=inventory[key]
                    assert hashlib.sha256(text.encode()).hexdigest()==inv['native_text_sha256']
                    try:decoded=parser(page,year)if parser is river else parser(page,year,registry)
                    except ValueError as e:
                        assert inv['reason']==str(e) and key not in saved;quarantined+=1;continue
                    assert len(decoded)==len(saved[key])==inv['records'];accepted+=1
                    page_cells=[]
                    for fresh,persisted in zip(decoded,saved[key]):
                        for field,value in fresh.items():assert persisted[field]==value,(folder,year,number,field)
                        assert persisted['date']is None and persisted['canonical_entity_id']is None and persisted['dwh_eligible']is False
                        cells=list(fresh['source_cells'])if parser is not river else[v['raw_value']for v in fresh['fields'].values()]
                        page_cells.extend(cells);rows_checked+=1;cells_checked+=len(cells)
                    # Independent native-word multiset accounting: each raw cell token must
                    # be backed by a distinct available token occurrence on this source page.
                    available=collections.Counter(w[4]for w in page.get_text('words'))
                    consumed=collections.Counter(t for cell in page_cells for t in cell.split())
                    assert not(consumed-available),(folder,year,number,consumed-available)
            year_inventory.append({'publication_year':year,'source_sha256':source['sha256'],'matched_title_pages':mentions,'accepted_pages':accepted,'quarantined_or_context_pages':quarantined,'title_absence_is_not_zero_measurements':mentions==0})
        assert seen==set(inventory) and rows_checked==m['records']
        reports.append({'folder':folder,'manifest_sha256':sha(directory/'manifest.json'),'records_read_back':rows_checked,'raw_cells_accounted_against_native_pdf_words':cells_checked,'page_inventory':year_inventory,'fresh_decode_and_saved_records_exact':True})
        print(folder,rows_checked,cells_checked,flush=True)
    stations,boundary,proofs=reviewed_stations(ROOT,[],ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');lookup={str(s['station_code']):s for s in stations}
    identities=[json.loads(l)for l in(base/'flood-identity-v2/candidate-identity-supplement.jsonl').read_text(encoding='utf8').splitlines()];bound=0
    for row in identities:
        if row['canonical_entity_id']is None:continue
        station=lookup[row['station_code']];label=re.sub(r'^\d+\.\s*(?:\d{5}\.\s*)?','',row['source_label']);parts=re.split(r'\s*[–—-]\s*',label,maxsplit=1)
        assert len(parts)==2 and normalized_label(parts[0])==normalized_label(station['water_object'])
        assert normalized_label(parts[1].rstrip('* '))==normalized_label(station['station_name'])
        assert row['canonical_entity_id']==station['canonical_entity_id']and row['boundary_sha256']==boundary;bound+=1
    result={'status':'VERIFIED_NATIVE_READBACK_AND_CONSERVATIVE_IDENTITY','source_books':len(sources),'datasets':reports,'flood_exact_code_waterbody_site_bindings_rechecked':bound,'verification_layers':['All input/artifact SHA256 checks.','Fresh full-source page inventory and adapter replay against every emitted field.','Independent source-word multiplicity accounting for all raw cells.','Separate exact provider+waterbody+site check for every bound flood row.','Visual regression samples: 2023 river forms A/B/C pages328/332/334; source-based tests also cover lake2001p154 and2023p377.'],'limits':['Full adapter replay is reproducibility evidence, not independent manual verification of every cell.','Unparsed compound cells, unsupported layouts, source-year conflicts and identity review remain explicit.','No DWH/KG writes; no completeness claim for all historical source tables.']}
    with a.output.open('x',encoding='utf8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
if __name__=='__main__':main()
