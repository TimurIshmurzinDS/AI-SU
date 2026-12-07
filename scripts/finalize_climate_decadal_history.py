"""Durable bounded-acquisition completion, isolated retries, clean and exact readback."""
import argparse,ctypes,json,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.clean_climate_decadal import run,read,sha
from scripts.verify_cleaned_climate_decadal import verify
def alive(pid):
    handle=ctypes.windll.kernel32.OpenProcess(0x1000,False,pid)
    if not handle:return False
    code=ctypes.c_ulong();ctypes.windll.kernel32.GetExitCodeProcess(handle,ctypes.byref(code));ctypes.windll.kernel32.CloseHandle(handle)
    return code.value==259
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--source',required=True,type=Path);ap.add_argument('--wait-pid',required=True,type=int);ap.add_argument('--output',required=True,type=Path);a=ap.parse_args()
    deadline=time.monotonic()+7200
    while alive(a.wait_pid):
        if time.monotonic()>deadline:raise TimeoutError('Acquisition deadline; no completion claim')
        time.sleep(10)
    plan=read(a.source/'request-plan.json');missing=[r for r in plan['requests']if not(a.source/'raw'/f"{r['id']}.json.proof.json").exists()]
    retry=None
    if missing:
        retry=a.source.with_name(a.source.name+'-retry-v2');retry.mkdir(exist_ok=False)
        updated=dict(plan,requests=missing,retry_of_plan_sha256=sha(a.source/'request-plan.json'))
        (retry/'request-plan.json').write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding='utf-8')
        with (retry/'acquisition.stdout.log').open('w',encoding='utf-8')as out,(retry/'acquisition.stderr.log').open('w',encoding='utf-8')as err:
            subprocess.run(['node','scripts/harvest_climate_decadal_bounded_v2.mjs','--plan',str(retry/'request-plan.json')],cwd=ROOT,stdout=out,stderr=err,timeout=1800,check=True)
        if any(not(retry/'raw'/f"{r['id']}.json.proof.json").exists()for r in missing):raise RuntimeError('Retry incomplete; raw outputs preserved')
    manifest=run(a.source,a.output,retry)
    if manifest['typed_tables']!=len(plan['requests']):raise RuntimeError('Not all requested tables typed; explicit source gaps remain')
    result=verify(a.output)
    result.update({'retry_requests':len(missing),'source_plan_sha256':sha(a.source/'request-plan.json'),'status':'ACQUIRED_CLEANED_VERIFIED_NO_DWH_WRITES'})
    with (a.source/'completion.json').open('x',encoding='utf-8')as f:json.dump(result,f,indent=2)
    print(json.dumps(result),flush=True)
if __name__=='__main__':main()
