"""Read-only progress/receipt verification for separate corrective persona archives."""
import collections,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'output/ecodata-kazhydromet-closure-20261118/climate'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verify(folder):
    planpath=folder/'request-plan.json';plan=json.loads(planpath.read_text(encoding='utf8'));counts=collections.Counter();remaining=[];changed=[];errors=[];records=[];supersession=[]
    for request in plan['requests']:
        rawpath=folder/'raw'/(request['id']+'.json');proofpath=rawpath.with_name(rawpath.name+'.proof.json')
        if not proofpath.exists():remaining.append(request['id']);continue
        try:
            proof=json.loads(proofpath.read_text(encoding='utf8'));raw=json.loads(rawpath.read_text(encoding='utf8'))
            assert proof['request']==request and proof['plan_sha256']==sha(planpath)
            assert proof['sha256']==sha(rawpath) and proof['bytes']==rawpath.stat().st_size
            assert proof['requested_inputs']==raw['source_inputs']==request['inputs']
            if proof['status']=='SOURCE_RETURNED_NULL_WIDGET_NOT_ABSENCE_PROOF':
                assert raw['source_render']['x_null'] and raw['source_render']['server_value']['x'] is None
                assert raw['source_render']['generation']>raw['output_generation_before'] and proof['rows'] is None
                counts['fresh_null_widget_not_absence']+=1
            else:
                t=raw['transport'];f=raw['freshness_pair'];first=f['first_transport']
                for pair in (t,first):
                    assert pair['request']['draw']==pair['response']['draw'] and pair['request']['draw']>pair['before_draw']
                    assert pair['request']['length']==-1 and pair['output_generation_after']>pair['output_generation_before']
                assert len(raw['rows'])==proof['rows']==raw['info']['recordsDisplay']==t['response']['recordsFiltered']
                assert f['first_rows_sha256']==f['second_rows_sha256']
                counts['fresh_nonempty' if raw['rows'] else 'fresh_empty_not_absence']+=1;counts['source_rows']+=len(raw['rows'])
                hidden=[c['id']for c in raw.get('controls',[])if ('station' in c['id']or c['id'].startswith('stn_'))and c['id']not in request['inputs']]
                if hidden:counts['responses_with_unrequested_station_selector']+=1
                if 'supersedes'in request:
                    oldpath=ROOT/request['supersedes']['source_path'];assert sha(oldpath)==request['supersedes']['source_sha256']
                    old=json.loads(oldpath.read_text(encoding='utf8'));assert old['source_inputs']==request['inputs']
                    supersession.append({'request_id':request['id'],'requested_inputs':request['inputs'],'old_path':str(oldpath.relative_to(ROOT)),'old_sha256':sha(oldpath),'corrected_path':str(rawpath.relative_to(ROOT)),'corrected_sha256':sha(rawpath),'proof_path':str(proofpath.relative_to(ROOT)),'proof_sha256':sha(proofpath),'selection_rule':'REPLACE_EXACT_REQUEST_VERSION_NEVER_AVERAGE','regional_exhaustiveness_verified':not bool(hidden),'actual_unrequested_station_controls':[c for c in raw.get('controls',[])if c['id']in hidden],'coverage_status':'IMPLICIT_STATION_SELECTOR_NOT_REGIONAL_COVERAGE'if hidden else'EXACT_REQUEST_ONLY_NOT_GENERAL_ABSENCE'})
                    if old['rows']!=raw['rows']:changed.append({'request_id':request['id'],'old_path':str(oldpath.relative_to(ROOT)),'old_sha256':sha(oldpath),'new_path':str(rawpath.relative_to(ROOT)),'new_sha256':sha(rawpath),'old_rows':len(old['rows']),'new_rows':len(raw['rows']),'unrequested_station_selectors':hidden})
            records.append({'request_id':request['id'],'raw_sha256':sha(rawpath),'proof_sha256':sha(proofpath),'status':proof['status']})
        except Exception as e:errors.append({'request_id':request['id'],'error_type':type(e).__name__})
    failures=[]
    failurepath=folder/'failures.jsonl'
    if failurepath.exists():
        for line in failurepath.read_text(encoding='utf8').splitlines():
            try: item=json.loads(line)
            except json.JSONDecodeError: continue # Writer may currently be appending the last line.
            failures.append({k:item.get(k)for k in ('request_id','error_type','error_message','at')})
    pending_failures=sorted({f['request_id']for f in failures if f['request_id']in remaining})
    return {'folder':str(folder.relative_to(ROOT)),'request_count':len(plan['requests']),'verified_responses':len(records),'remaining_count':len(remaining),'remaining_request_ids':remaining,'counts':dict(counts),'changed_old_responses':changed,'effective_supersession_map':supersession,'failure_attempt_count':len(failures),'pending_failed_request_count':len(pending_failures),'pending_failed_request_ids':pending_failures,'failure_attempts':failures,'errors':errors,'records':records}
def main():
    results=[verify(BASE/name)for name in ('persona-empty-corrections','persona-station-corrections','persona-physical-followup','persona-wind-followup') if (BASE/name/'request-plan.json').exists()]
    now=datetime.now(timezone.utc);receipt={'status':'VERIFIED_AVAILABLE_RESPONSES_PENDING_ACQUISITION' if any(r['remaining_count'] for r in results)else'ALL_PLANNED_RESPONSES_VERIFIED',
        'verified_at':now.isoformat(),'results':results,'limitations':['NULL-widget and empty response do not prove absence.','Baseline freshness remains provisional beyond exact checked/corrected requests.','Unrequested hidden station controls prohibit treating such response as an exhaustive regional table.','Corrected raw supersedes exact request in a future normalized view; never average source versions.','No DWH/KG writes.']}
    if any(r['errors']for r in results):receipt['status']='VERIFICATION_FAILED'
    folder=BASE/'corrective-verification';folder.mkdir(exist_ok=True);p=folder/(now.strftime('%Y%m%dT%H%M%S%f')+'.json');p.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'receipt':str(p),'status':receipt['status'],'results':[{k:r[k]for k in ('folder','request_count','verified_responses','remaining_count','counts','pending_failed_request_count','errors')}for r in results]}))
if __name__=='__main__':main()
