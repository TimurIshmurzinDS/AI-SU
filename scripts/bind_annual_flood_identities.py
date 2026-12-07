"""Source-qualified exact station/site subset; no code-only assignment."""
import argparse,collections,hashlib,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'AI-For-Energy-parser')]
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
from src.facts.adapters.kazhydromet_annual_daily import normalized_label
def resolve(row,station):
    if station is None:return None
    if str(station['station_code'])!=row['station_code']:return None
    label=re.sub(r'^\d+\.\s*(?:\d{5}\.\s*)?','',row['station_label'])
    parts=re.split(r'\s*[–—-]\s*',label,maxsplit=1)
    if len(parts)!=2:return None
    if normalized_label(parts[0])!=normalized_label(station['water_object']):return None
    if normalized_label(parts[1].rstrip('* '))!=normalized_label(station['station_name']):return None
    return station['canonical_entity_id']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--folder',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--scope-manifest',type=Path,default=ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');a=ap.parse_args()
    source=a.folder.resolve();out=a.output.resolve();assert source.is_relative_to(ROOT) and out.is_relative_to(ROOT)
    m=json.loads((source/'manifest.json').read_text(encoding='utf8'))
    for artifact in m['artifacts']:assert sha(ROOT/artifact['path'])==artifact['sha256']
    stations,boundary,proofs=reviewed_stations(ROOT,[],a.scope_manifest);lookup={str(s['station_code']):s for s in stations};scope=json.loads(a.scope_manifest.read_text(encoding='utf8'))
    rows=[];counts=collections.Counter();raw=source/'source-events.jsonl'
    for r in map(json.loads,raw.read_text(encoding='utf8').splitlines()):
        s=lookup.get(r['station_code']);entity=resolve(r,s);status='EXACT_CODE_WATERBODY_SITE_IN_SCOPE'if entity else('SITE_IDENTITY_REVIEW_REQUIRED'if s else'OUTSIDE_REVIEWED_REGISTRY');counts[status]+=1
        rows.append({'candidate_id':r['candidate_id'],'station_code':r['station_code'],'source_label':r['station_label'],'registry_label':None if s is None else{'water_object':s['water_object'],'station_name':s['station_name']},'canonical_entity_id':entity,'identity_status':status,'scope_id':scope['scope_id']if entity else None,'boundary_sha256':boundary,'dwh_eligible':False})
    out.mkdir(parents=True,exist_ok=False);p=out/'candidate-identity-supplement.jsonl';p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n'for r in rows),encoding='utf8')
    result={'status':'EXACT_IDENTITY_SUBSET_STAGING_ONLY','records':len(rows),'counts':dict(counts),'source':{'path':raw.relative_to(ROOT).as_posix(),'sha256':sha(raw)},'registry_proofs':proofs,'scope_manifest_sha256':sha(a.scope_manifest),'artifact':{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)},'rule':'Code and normalized source waterbody/site must all match. Source asterisk preserved but excluded from site comparison as published withdrawal marker. No new entities or code-only links.'}
    (out/'manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(dict(counts)))
if __name__=='__main__':main()
