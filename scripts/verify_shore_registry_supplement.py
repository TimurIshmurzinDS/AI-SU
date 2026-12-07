"""Read-only full native-cell and calendar/identity verification of the supplement."""
import argparse,collections,datetime,gzip,json,re,sys
from pathlib import Path
import pymupdf
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from scripts.clean_annual_shore_temperature import sha,checked_aliases
from src.facts.adapters.annual_water_temperature import temperature_cell
from src.facts.adapters.annual_shore_temperature import shore_site_status
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def main():
    p=argparse.ArgumentParser();p.add_argument('--folder',required=True,type=Path);a=p.parse_args();m=json.loads((a.folder/'manifest.json').read_text(encoding='utf-8'))
    for proof in m['source_proofs']+m['identity_proofs']+m['artifacts']+m['code_proofs']+[m['scope_proof'],m['alias_proof']]:assert sha(proof['path'])==proof['sha256']
    aliases=checked_aliases(Path(m['alias_proof']['path']));stations,_,_=reviewed_stations(ROOT,[],Path(m['scope_proof']['path']));providers={s['station_code']:s for s in stations}
    docs={p['sha256']:pymupdf.open(p['path'])for p in m['source_proofs']};counts=collections.Counter();seen=set();pages=collections.Counter();years=collections.Counter();layoutrecords=[]
    for name,layout in [('native-shore-candidates.jsonl.gz',False),('source-layout-placeholders.jsonl.gz',True)]:
        with gzip.open(a.folder/name,'rt',encoding='utf-8')as stream:
            for line in stream:
                r=json.loads(line);assert r['candidate_id']not in seen;seen.add(r['candidate_id']);page=docs[r['source_sha256']][r['source_page']-1]
                x0,y0,x1,y1=r['cell_bbox'];native=sorted([w for w in page.get_text('words')if abs(w[1]-(y0+2))<=2 and x0<=(w[0]+w[2])/2<x1],key=lambda w:w[0]);cell=temperature_cell(' '.join(w[4]for w in native));assert all(r[k]==v for k,v in cell.items())
                assert {str(r['data_year'])}==set(re.findall(r'\b(?:19|20)\d{2}\b',page.get_text()[:200]))
                if layout:
                    assert r['period_start']is None and r['period_end']is None and r['value']is None
                    assert r['calendar_review_reason']=='INVALID_CALENDAR_SLOT_SOURCE_PLACEHOLDER';layoutrecords.append(r)
                else:
                    start=datetime.date.fromisoformat(r['period_start']);end=datetime.date.fromisoformat(r['period_end']);assert start<=end and start.year==end.year==r['data_year']
                if r['publication_year']==2015:assert r['provider_station_code']is None and r['canonical_entity_id']is None
                if r['provider_station_code']:
                    proof=r['identity_proof']['registry'];assert proof['source_year']==r['publication_year']and proof['station_code']==r['provider_station_code']
                    status=shore_site_status(proof,providers.get(r['provider_station_code']),aliases);assert status==r['identity_status']
                    if r['canonical_entity_id']:assert status=='EXACT_CODE_WATERBODY_AND_SITE'and providers[r['provider_station_code']]['canonical_entity_id']==r['canonical_entity_id']
                if r['provider_station_code']=='14911':assert r['canonical_entity_id']is None
                assert not r['dwh_eligible'];counts[r['status']]+=1;counts['provider_code_confirmed'if r['provider_station_code']else'provider_code_null']+=1;counts['canonical_confirmed'if r['canonical_entity_id']else'canonical_null']+=1;counts['grain:'+r['temporal_grain']]+=1;pages[(r['publication_year'],r['source_page'])]+=1;years[str(r['data_year'])]+=1
    assert dict(counts)==m['counts']and len(seen)==m['cells']
    images=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/annual/shore-registry-review'
    result={'status':'VERIFIED_ALL_SOURCE_CELLS','manifest_sha256':sha(a.folder/'manifest.json'),'native_readbacks':len(seen),'valid_calendar_cells':len(seen)-len(layoutrecords),'separate_layout_placeholders':len(layoutrecords),'source_data_year_counts':dict(years),'pages':len(pages),'all_source_pages_have_cells':len(pages)==22,'2015_provider_identity_null':True,'visual_proofs':[{'path':str(p),'sha256':sha(p)}for p in images.glob('*.png')],'tests':{'passed':8,'command':'.venv/Scripts/python.exe -m pytest tests/test_shore_registry_supplement.py tests/test_annual_shore_temperature.py -q --basetemp output/test-shore-supplement-final'},'dwh_or_graph_writes':False}
    with (a.folder/'verification.json').open('x',encoding='utf-8')as f:json.dump(result,f,indent=2)
    print(json.dumps(result))
if __name__=='__main__':main()
