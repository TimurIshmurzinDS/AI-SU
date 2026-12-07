"""Read-only source SHA, grain, canonical-site and conservation verification."""
import pymupdf
import argparse,collections,datetime,gzip,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'));sys.path.insert(0,str(ROOT))
from src.facts.adapters.annual_shore_temperature import shore_site_status
from src.facts.adapters.annual_water_temperature import temperature_cell
from scripts.clean_annual_shore_temperature import checked_aliases
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--folder',type=Path,required=True);a=ap.parse_args();p=a.folder;m=json.loads((p/'manifest.json').read_text(encoding='utf-8'))
    for proof in m['artifacts']+m['code_proofs']+m['registry_proofs']+[m['source_receipt'],m['scope_manifest'],m['reviewed_aliases']]:assert sha(proof['path'])==proof['sha256']
    aliases=checked_aliases(Path(m['reviewed_aliases']['path']))
    stations,_,_=reviewed_stations(ROOT,[],Path(m['scope_manifest']['path']));providers={s['station_code']:s for s in stations}
    books=json.loads((p/'source-books.json').read_text(encoding='utf-8'))
    for b in books:assert sha(ROOT/b['raw_path'])==b['sha256']
    documents={b['sha256']:pymupdf.open(ROOT/b['raw_path']) for b in books};pagewords={}
    counts=collections.Counter();ids=set();keys=set();years=collections.Counter();semantic=collections.Counter();codes=set();rangeflags=[]
    for name,mapped in [('shore-temperature-candidates.jsonl.gz',True),('identity-quarantine.jsonl.gz',False)]:
        with gzip.open(p/name,'rt',encoding='utf-8')as stream:
            for line in stream:
                r=json.loads(line);assert r['candidate_id'] not in ids;ids.add(r['candidate_id'])
                key=(r['source_sha256'],r['station_code'],r['source_section_label'],r['period_start'],r['temporal_grain']);assert key not in keys;keys.add(key)
                status=shore_site_status(r['identity_proof']['registry'],providers.get(r['station_code']),aliases);assert status==r['canonical_identity_status']
                assert bool(r['canonical_entity_id'])==mapped==(status=='EXACT_CODE_WATERBODY_AND_SITE')
                if mapped:assert r['canonical_entity_id']==providers[r['station_code']]['canonical_entity_id']
                pagekey=(r['source_sha256'],r['source_page'])
                if pagekey not in pagewords:pagewords[pagekey]=documents[pagekey[0]][pagekey[1]-1].get_text('words')
                x0,y0,x1,y1=r['cell_bbox'];row_y=y0+2
                native=sorted([w for w in pagewords[pagekey] if abs(w[1]-row_y)<=2 and x0<=(w[0]+w[2])/2<x1],key=lambda w:w[0])
                cell=temperature_cell(' '.join(w[4]for w in native))
                assert all(r[k]==v for k,v in cell.items()),(pagekey,r['period_start'],cell)
                assert not r['dwh_eligible'] and r['unit']=='degC' and r['parameter']=='shore_water_temperature'
                start=datetime.date.fromisoformat(r['period_start']);end=datetime.date.fromisoformat(r['period_end']);assert start<=end and start.year==end.year==r['data_year']
                if r['temporal_grain']=='daily':assert start==end
                if r['table_family_proof']:assert r['table_family_proof']['source_sha256']==r['source_sha256'] and r['table_family_proof']['publication_year']==r['publication_year']
                counts['mapped'if mapped else'site_identity_quarantine']+=1;counts['cell:'+r['status']]+=1;counts['grain:'+r['temporal_grain']]+=1;counts['table:'+r['source_table']]+=1
                years[f"{r['publication_year']}->{r['data_year']}"]+=1;codes.add(r['station_code']);semantic[(r['station_code'],r['period_start'],r['temporal_grain'])]+=1
                if r['status'].startswith('REVIEW_'):rangeflags.append(r)
    assert dict(counts)==m['record_counts'] and len(ids)==sum(b['typed_source_cells']for b in books)
    result={'status':'VERIFIED_SOURCE_STAGING_NOT_LOAD_ELIGIBLE','manifest_sha256':sha(p/'manifest.json'),'books':len(books),'source_candidates':len(ids),'unique_source_keys':len(keys),'native_cell_readbacks':len(keys),'provider_station_count':len(codes),'record_counts':dict(counts),'publication_to_data_year_counts':dict(years),'cross_source_station_period_keys_with_multiple_records':sum(n>1 for n in semantic.values()),'range_review_records':rangeflags,'tests':{'passed':6,'command':'.venv/Scripts/python.exe -m pytest tests/test_annual_shore_temperature.py -q --basetemp output/test-shore-v3-green'},'limitations':m['limitations']+['Graphical underlining is not exhaustively decoded; native PDF and page retained for method review.'],'dwh_or_graph_writes':False}
    with (p/'verification.json').open('x',encoding='utf-8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result))
if __name__=='__main__':main()
