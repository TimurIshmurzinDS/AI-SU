"""Classify repeated visible provider errors without claiming fresh data or absence."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.normalize_persona_closure import BASE,canonical_bytes,sha,proof
OUTPUT=BASE/'provider-errors-final-v1.json'
REASON='REQUEST_BLOCKED_WITH_PROVIDER_ERROR_VISIBLE_NO_FRESH_DATA'
FOLDERS=('persona-empty-corrections','persona-station-corrections','persona-physical-followup','persona-wind-followup')

def repeated_provider_errors(request,attempts):
    found=[]
    for index,item in enumerate(attempts):
        debug=item.get('debug')or{}
        if item.get('request_id')==request['id'] and debug.get('source_inputs')==request['inputs'] and 'An error has occurred.'in debug.get('pane_text',''):
            found.append({'line_index':index,'at':item.get('at'),'error_type':item.get('error_type'),'error_message':item.get('error_message'),
                'exact_actual_inputs':debug['source_inputs'],'debug_sha256':__import__('hashlib').sha256(canonical_bytes(debug)).hexdigest(),
                'visible_provider_error':'An error has occurred. Check your logs or contact the app author for clarification.'})
    return found if len(found)>=2 else []

def main(output_path: Path | None = None):
    out=Path(output_path) if output_path is not None else OUTPUT
    if not out.is_absolute():out=ROOT/out
    blocked=[];pending=[];plans=[]
    for name in FOLDERS:
        folder=BASE/name;planpath=folder/'request-plan.json';plan=json.loads(planpath.read_text(encoding='utf8'));plans.append(proof(planpath))
        fp=folder/'failures.jsonl';attempts=[json.loads(line)for line in fp.read_text(encoding='utf8').splitlines()]if fp.exists()else[]
        for request in plan['requests']:
            if (folder/'raw'/(request['id']+'.json.proof.json')).exists():continue
            evidence=repeated_provider_errors(request,attempts)
            if evidence:
                snapshot=BASE/'provider-error-evidence'/(sha(fp)+'.jsonl');snapshot.parent.mkdir(exist_ok=True)
                if snapshot.exists():assert snapshot.read_bytes()==fp.read_bytes()
                else:snapshot.open('xb').write(fp.read_bytes())
                blocked.append({'folder':name,'request':request,'plan_proof':proof(planpath),'failure_log_proof':proof(snapshot),'original_failure_log_path':fp.relative_to(ROOT).as_posix(),'attempts':evidence,
                    'status':REASON,'fresh_error_event_verified':False,'fresh_data_available':False,'rows':None,'data_absence_proven':False})
            else:pending.append({'folder':name,'request_id':request['id'],'reason':'UNPROCESSED_OR_NO_REPEATABLE_PROVIDER_ERROR_PROOF'})
    result={'status':'COMPLETE_WITH_SOURCE_GAPS'if blocked and not pending else'PENDING_UNPROCESSED'if pending else'NO_PROVIDER_BLOCKED_REQUESTS',
        'plan_proofs':plans,'blocked_requests':blocked,'pending_unprocessed':pending,'policy':'Visible provider error only; fresh error event unverified. Hidden prior tables are not data; no absence claim.'}
    data=canonical_bytes(result)
    if out.exists():assert out.read_bytes()==data,'Immutable provider error ledger differs'
    else:out.open('xb').write(data)
    print(json.dumps({'path':str(out),'blocked':len(blocked),'pending':len(pending),'sha256':sha(out)}))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=None);main(parser.parse_args().output)
