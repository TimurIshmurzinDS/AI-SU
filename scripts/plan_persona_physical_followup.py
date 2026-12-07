"""Plan only reviewed temperature/precipitation tables not already in corrective jobs."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.normalize_persona_closure import BASE,FOLDERS,sha,canonical_bytes,proof
from scripts.normalize_persona_effective_corpus import request_key
TABLES={'01','07','ej_01','ej_07','spr_temp_01','spr_precip_2_1'}
def main(wind=False):
    prior=[];already=set()
    for name in ('persona-empty-corrections','persona-station-corrections')+(('persona-physical-followup',)if wind else()):
        p=BASE/name/'request-plan.json';prior.append(proof(p));already.update(request_key(r)for r in json.loads(p.read_text(encoding='utf8'))['requests'])
    requests=[];seen=set();sourceplans=[]
    for name in FOLDERS:
        p=BASE/name/'request-plan.json';sourceplans.append(proof(p))
        for r in json.loads(p.read_text(encoding='utf8'))['requests']:
            key=request_key(r)
            if r['table']not in ({'04','ej_04'}if wind else TABLES) or key in already or key in seen:continue
            raw=BASE/name/'raw'/(r['id']+'.json');seen.add(key)
            requests.append({**r,'id':name+'--'+r['id'],'supersedes':{'source_path':raw.relative_to(ROOT).as_posix(),'source_sha256':sha(raw),'original_request':r}})
    result={'source_url':'http://ecodata.kz:3838/app_persona/','snapshot_date':'2026-11-18','requests':requests,
        'prior_corrective_plan_proofs':prior,'baseline_plan_proofs':sourceplans,'tables':sorted({'04','ej_04'}if wind else TABLES),
        'purpose':'FRESH_REVIEWED_WATER_ENERGY_PHYSICAL_TABLES','limitations':['Exact inputs deduplicated against both prior jobs, including their pending retries.','No date later than original snapshot added.','Other unreviewed baseline tables remain provisional, not declared closed.']}
    out=BASE/('persona-wind-followup'if wind else'persona-physical-followup');out.mkdir(exist_ok=True);p=out/'request-plan.json';data=canonical_bytes(result)
    if p.exists():assert p.read_bytes()==data
    else:p.write_bytes(data)
    print(json.dumps({'plan':str(p),'requests':len(requests),'sha256':sha(p)}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--wind',action='store_true');main(p.parse_args().wind)
