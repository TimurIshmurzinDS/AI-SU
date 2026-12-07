"""Attach exact facility-name corroboration, not inferred coordinates or current status."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.stage_china_hydropower import OUT,save,digest

NAMES={'L100001063062':['哈拉军'],'L100000600875':['吉林台一级'],'L100001045440':['吉林台二级'],
'L100000600917':['库什塔依'],'L100000601043':['尼勒克一级'],'L100000601079':['恰甫其海'],
'L100000601109':['萨里克特'],'L100000601121':['山口水电站','山口14.1'],
'L100000601166':['斯木塔斯'],'L100000601190':['塔勒德萨依'],'L100000601238':['温泉水电站','温泉（电站）'],
'L100000601322':['雅玛渡'],'L100001045458':['托海水电站'],'L100000601373':['昭苏抽水蓄能']}
def main():
    sources=json.loads((OUT/'primary-source-manifest.json').read_text(encoding='utf8'))['sources'];rows=[]
    for code,names in NAMES.items():
        proofs=[]
        for s in sources:
            if s['status']!='ACQUIRED':continue
            folder=OUT/'primary-sources'/s['source_id'];p=folder/'extracted.txt'
            if not p.exists():continue
            t=''.join(p.read_text(encoding='utf8').split())
            matches=[n for n in names if n in t]
            if matches:proofs.append({**s,'matched_facility_names':matches,'evidence_semantics':'Exact facility name in geographically scoped primary document; no coordinate or current operating-status inference'})
        rows.append({'gem_location_id':code,'primary_identity_corroboration':proofs,'status':'PRIMARY_NAME_CORROBORATED' if proofs else 'SNAPSHOT_ONLY_PENDING_PRIMARY_REVIEW'})
    save(OUT/'primary-identity-review.json',{'records':rows,'artifacts':[{'path':str(p.relative_to(OUT.parents[3])).replace('\\','/'),'sha256':digest(p)} for p in []]})
    print(json.dumps({'corroborated':sum(bool(r['primary_identity_corroboration']) for r in rows),'snapshot_only':[r['gem_location_id'] for r in rows if not r['primary_identity_corroboration']]}))
if __name__=='__main__':main()
