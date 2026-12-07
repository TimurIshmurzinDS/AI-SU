"""Read-only exact source-cell audit of a frozen effective corpus."""
import argparse,hashlib,json,sys
from pathlib import Path
from datetime import date,datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.normalize_persona_closure import sha,canonical_bytes,header_paths,period_metadata,identity_context,resolve_station
from scripts.normalize_persona_effective_corpus import reviewed_physical_spec,resolve_selector,cutoff_date,validate_fresh,implicit_selectors,typed_cell,temperature_unit_proof,precipitation_unit_proof,validate_blocked,PROVIDER_ERROR_REASON

def verify_typed_record(r,raw,headers,entry,stations,names,regions,snapshot,physical=False):
    assert entry['freshness_proven'] is True and entry['normalization_included'] is True
    assert not implicit_selectors(raw,entry['request'])
    request=entry['request'];row=raw['rows'][r['row_index']];header=headers[r['column_index']]
    assert row[r['column_index']]==r['raw_value'] and row==r['raw_row'] and header==r['source_header']
    assert raw['source_inputs']==r['request_inputs']==request['inputs']
    expected=typed_cell(r['raw_value'],header);spec=reviewed_physical_spec(request['table'],header,r['column_index'])if physical else None
    for key,value in expected.items():
        if key=='loader_eligible' or (key=='unit' and physical):continue
        assert r[key]==value,(key,'Typed source mismatch')
    period=period_metadata(request['table'],request['inputs']);assert r['period']==period
    assert r['table_id']==request['table'] and r['snapshot_cutoff']==snapshot
    assert r['observation_date']==cutoff_date(request['table'],request['inputs'],row[0],snapshot)
    if 'station_id'in request:code=resolve_selector(request,stations,names,regions,None if request['table']=='19'else row[0])
    else:code,_=resolve_station(row[0],request['inputs'].get('region_'+request['table'],'ALL'),stations,names,regions)
    assert code is not None and r['station_id']==code and r['entity_id']==stations[code]['canonical_entity_id']
    if physical:
        assert spec is not None and (period['period_end']is None or period['period_end']<=snapshot)
        for key,value in spec.items():assert r[key]==value,(key,'Physical source specification mismatch')
        assert r['missing'] or r['value_numeric']is not None
        if r['unit']in ('mm','m/s')and r['value_numeric']is not None:assert r['value_numeric']>=0
        expected_key=hashlib.sha256(canonical_bytes([code,spec['parameter_id'],period,spec['aggregation_period']])).hexdigest()
        assert r['key']==expected_key
    else:assert r['loader_eligible']is False

def verify(folder):
    folder=Path(folder).resolve();m=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
    for a in m['artifacts']:assert sha(folder/a['path'])==a['sha256']
    scope,stations,names,regions,_=identity_context();assert scope['scope_id']==m['scope_id'] and scope['boundary_sha256']==m['boundary_sha256']
    assert m['temperature_unit_proof']==temperature_unit_proof()
    assert m['precipitation_unit_proof']==precipitation_unit_proof()
    for a in m['identity_proofs']+m['plan_proofs']:assert sha(ROOT/a['path'])==a['sha256']
    sources={};headers={};eligible={};provisional=set();blocked_count=0
    for line in (folder/'effective-requests.jsonl').read_text(encoding='utf8').splitlines():
        entry=json.loads(line);p=ROOT/entry['source']['path'];assert sha(p)==entry['source']['sha256']
        if entry.get('provider_blocked'):
            assert entry['freshness_proven']is False and entry['normalization_included']is False and entry['status']==PROVIDER_ERROR_REASON
            validate_blocked(entry['provider_blocked']);blocked_count+=1;continue
        if entry['normalization_included']:
            assert entry['freshness_proven']is True and entry['status']=='FRESH_VERIFIED'
            raw=json.loads(p.read_text(encoding='utf8'));receipt=json.loads((ROOT/entry['receipt']['path']).read_text(encoding='utf8'))
            assert sha(ROOT/entry['receipt']['path'])==entry['receipt']['sha256']
            validate_fresh(raw,entry['request'],receipt)
            eligible[entry['source']['sha256']]=entry
        else:provisional.add(entry['source']['sha256'])
    cells=0
    for line in (folder/'cells.jsonl').open(encoding='utf8'):
        r=json.loads(line);digest=r['source_sha256'];assert digest in eligible
        if digest not in sources:
            sources[digest]=json.loads((ROOT/r['source_path']).read_text(encoding='utf8'));headers[digest]=header_paths(sources[digest]['header_html'])
        verify_typed_record(r,sources[digest],headers[digest],eligible[digest],stations,names,regions,m['snapshot_cutoff'])
        cells+=1
    conflicts={json.loads(line)['key']for line in (folder/'conflicts.jsonl').open(encoding='utf8')}
    physical=0;seen=set()
    for line in (folder/'physical-observations.jsonl').open(encoding='utf8'):
        r=json.loads(line);assert r['key']not in conflicts and r['loader_eligible']is True
        assert r['key']not in seen;seen.add(r['key'])
        digest=r['source_sha256'];assert digest in eligible
        verify_typed_record(r,sources[digest],headers[digest],eligible[digest],stations,names,regions,m['snapshot_cutoff'],physical=True)
        assert r['source_cells']
        for c in r['source_cells']:
            digest=c['source_sha256'];assert digest in eligible
            verify_typed_record(c,sources[digest],headers[digest],eligible[digest],stations,names,regions,m['snapshot_cutoff'],physical=True)
            assert c['key']==r['key']and c['value_numeric']==r['value_numeric']and c['missing']==r['missing']
        physical+=1
    assert cells==m['counts']['typed_source_cells'] and physical==m['counts']['physical_records']
    assert blocked_count==m['counts'].get('source_provider_blocked_requests',0)
    result={'status':'PASS','manifest_sha256':sha(folder/'manifest.json'),'exact_source_cells':cells,'physical_records':physical,'conflicting_keys':len(conflicts),'provisional_or_implicit_sources_excluded':len(provisional),'source_provider_blocked_requests':blocked_count,'no_dwh_kg_writes':True}
    out=folder.parent/(folder.name+'-verification-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json');out.write_bytes(canonical_bytes(result));print(json.dumps({'receipt':str(out),**result}));return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--folder',required=True);verify(p.parse_args().folder)
