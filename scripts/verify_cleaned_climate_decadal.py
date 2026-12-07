"""Independent raw-cell and identity-quarantine readback for decadal staging."""
import argparse,collections,gzip,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.clean_climate_decadal import read,sha,headers,typed_cell
from scripts.climate_decadal_validation import validate_source,calendar_period
def verify(folder):
    folder=Path(folder);manifest=read(folder/'manifest.json');plan=read(manifest['source_plan']['path'])
    for p in manifest['source_proofs']+manifest['artifacts']+manifest['code_proofs']+[manifest['source_plan']]+plan['source_proofs']:
        assert sha(p['path'])==p['sha256']
    counts=collections.Counter();keys=set();raws={};identity=collections.defaultdict(list);years=collections.Counter()
    for station in plan['stations']:identity[station['decadal_source_name']].append(station)
    with gzip.open(folder/'typed-source-candidates.jsonl.gz','rt',encoding='utf-8')as stream:
        for line in stream:
            r=json.loads(line);assert r['candidate_id']not in keys;keys.add(r['candidate_id'])
            if r['source_path']not in raws:
                d=read(r['source_path']);proof=read(r['source_path']+'.proof.json');request=next(q for q in plan['requests']if q['id']==proof['request']['id']);validate_source(d,proof,request);raws[r['source_path']]=(d,headers(d['header_html']))
            d,hs=raws[r['source_path']];row=d['rows'][r['source_row']-1];col=r['source_column']
            assert hs[col]==r['parameter_source_header']
            cell=typed_cell(row[col],' / '.join(hs[col]));assert all(r[k]==v for k,v in cell.items())
            assert r['source_station_name']==row[0]and r['source_year']==row[1]and r['source_month']==row[2]and r['source_slot']==row[3].strip()
            assert not r['dwh_eligible']
            mapped=bool(r['canonical_entity_id']);stations=identity[row[0]]
            if mapped:assert len(stations)==1 and r['canonical_entity_id']==stations[0]['reviewed_canonical_identity']['canonical_entity_id']and r['duplicate_status']=='NONE'
            if len(stations)>1:assert not mapped
            counts[r['status']]+=1;counts['MAPPED_IDENTITY'if mapped else'IDENTITY_QUARANTINE']+=1
            if r['duplicate_status']!='NONE':counts[r['duplicate_status']]+=1
            period=calendar_period(r['source_year'],r['source_month'],r['source_slot'],manifest['snapshot_date']);assert all(r[k]==v for k,v in period.items())
            counts['period:'+period['snapshot_period_status']]+=1
            future=period['snapshot_period_status']=='FUTURE_SOURCE_PERIOD'and r['value']is not None
            assert r['source_quality_flags']==(['FUTURE_PERIOD_NUMERIC_QUARANTINE']if future else[])
            if future:assert r['source_value_review_required'];counts['FUTURE_PERIOD_NUMERIC_QUARANTINE']+=1
            years[str(r['source_year'])]+=1
    assert dict(counts)==manifest['counts']and len(keys)==manifest['unique_source_cells']
    result={'status':'VERIFIED_ALL_NATIVE_CELL_READBACKS','source_cells':len(keys),'source_tables':len(raws),'source_year_cell_counts':dict(years),'manifest_sha256':sha(folder/'manifest.json'),'dwh_or_graph_writes':False}
    with (folder/'verification.json').open('x',encoding='utf-8')as f:json.dump(result,f,indent=2)
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--folder',required=True);a=p.parse_args();print(json.dumps(verify(a.folder)))
