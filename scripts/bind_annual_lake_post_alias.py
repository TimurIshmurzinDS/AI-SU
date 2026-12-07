"""Approved waterbody-only alias bridge; exact station site and code still mandatory."""
import argparse,collections,gzip,hashlib,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'AI-For-Energy-parser')]
from src.orchestration.kazhydromet_hydro_refresh import reviewed_stations
from src.facts.adapters.kazhydromet_annual_daily import normalized_label
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def resolve(proof,provider,aliases):
    if not provider or proof['station_code']=='14911':return None
    if str(provider['station_code'])!=proof['station_code']:return None
    parts=re.split(r'\s+[–—-]\s+',proof['station_label'],maxsplit=1)
    if len(parts)!=2 or normalized_label(parts[1])!=normalized_label(provider['station_name']):return None
    water=parts[0]
    for alias in aliases:water=re.sub(r'(?<!\w)'+re.escape(alias['source_token'])+r'(?!\w)',alias['canonical_token'],water)
    if normalized_label(water)!=normalized_label(provider['water_object']):return None
    return provider['canonical_entity_id']
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();out=a.output.resolve();assert out.is_relative_to(ROOT)
    base=ROOT/'output/cleaning-20261119/annual';aliaspath=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/reviewed-waterbody-aliases.json';aliases=json.loads(aliaspath.read_text(encoding='utf8'))
    for alias in aliases['aliases']:assert sha(ROOT/alias['source_image_path'])==alias['source_image_sha256']
    p=aliases['canonical_alias_readback'];assert sha(ROOT/p['path'])==p['sha256']
    stations,boundary,proofs=reviewed_stations(ROOT,[],ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json');lookup={str(s['station_code']):s for s in stations};records=[];counts=collections.Counter()
    raw=base/'lake-levels-v4/unmapped-source-candidates.jsonl.gz'
    with gzip.open(raw,'rt',encoding='utf8')as f:
        for line in f:
            r=json.loads(line);entity=resolve(r['station_identity_proof'],lookup.get(r['station_code']),aliases['aliases'])
            if entity:
                records.append({'candidate_id':r['candidate_id'],'station_code':r['station_code'],'canonical_entity_id':entity,'source_sha256':r['source_sha256'],'source_page':r['source_page'],'identity_method':'REVIEWED_WATERBODY_TOKEN_ALIAS_EXACT_PROVIDER_CODE_AND_SITE','alias_proof_sha256':sha(aliaspath),'dwh_eligible':False});counts[r['station_code']]+=1
    out.mkdir(exist_ok=False,parents=True);p=out/'candidate-identity-supplement.jsonl';p.write_text(''.join(json.dumps(r)+'\n'for r in records),encoding='utf8')
    m={'status':'REVIEWED_IDENTITY_SUPPLEMENT_NO_DWH_WRITE','records':len(records),'counts_by_station':dict(counts),'excluded_14911':True,'source':{'path':raw.relative_to(ROOT).as_posix(),'sha256':sha(raw)},'alias_proof':{'path':aliaspath.relative_to(ROOT).as_posix(),'sha256':sha(aliaspath)},'station_registry_proofs':proofs,'artifact':{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)},'boundary_sha256':boundary}
    (out/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps({'records':len(records),'counts':dict(counts)}))
if __name__=='__main__':main()
