"""Reviewed exact lake-name equivalences; additive candidate identity supplement only."""
import argparse,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BALKHASH='ent_574a2e7e7c6d589ea0162d407a844559'
KAPSHAGAY='ent_4396a0356666577bab41322f0db38c0a'
LABELS={BALKHASH:['оз. Балхаш','оз. Балкаш','Оз. Балкаш','оз. Балкаш (Балхаш)'],
        KAPSHAGAY:['вдхр. Капчагайское','вдхр. Капшагай','вдхр Капшагай','вдхр. Капшагай (Капчагайское)','вдхр. Капшагай (2010 г.)','вдхр. Капшагай (2011 г.)']}
def reviewed_identity(label):
    return next((entity for entity,labels in LABELS.items()if label in labels),None)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,d):p.write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf8')
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);a=ap.parse_args()
    base=ROOT/'output/cleaning-20261119/annual';out=a.output.resolve();assert out.is_relative_to(ROOT)
    readback=ROOT/'output/ecodata-kazhydromet-closure-20261118/cleaning-20261119/mean-lake-canonical-readback.json'
    proof=json.loads(readback.read_text(encoding='utf8'));aliases=proof['aliases'];entities={e['entity_id']:e for e in proof['entities']}
    assert any(x['entity_id']==BALKHASH and x['alias']=='Балхаш'for x in aliases)
    assert any(x['entity_id']==KAPSHAGAY and x['alias']=='Капшагайское Водохранилище'for x in aliases)
    assert entities[KAPSHAGAY]['metadata']['geonames_id']=='1519947'
    assert {BALKHASH,KAPSHAGAY}<={x['entity_id']for x in proof['scope_membership']if x['scope_id']=='balkhash-alakol-kz-v1'}
    inputs=[];rows=[]
    for folder in ['lake-mean-levels-v4','lake-mean-2007-manual-v1']:
        manifest=json.loads((base/folder/'manifest.json').read_text(encoding='utf8'))
        for artifact in manifest['artifacts']:assert sha(ROOT/artifact['path'])==artifact['sha256']
        p=base/folder/'source-candidates.jsonl';inputs.append({'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)})
        rows.extend(json.loads(line)for line in p.read_text(encoding='utf8').splitlines())
    # Printed parenthetical pairs establish spelling/name equivalence, not fuzzy similarity.
    bridges={entity:next(r for r in rows if r['source_waterbody_label']==label)for entity,label in [(BALKHASH,'оз. Балкаш (Балхаш)'),(KAPSHAGAY,'вдхр. Капшагай (Капчагайское)')]}
    out.mkdir(parents=True,exist_ok=False)
    qualification={'status':'REVIEWED_EXACT_NAME_EQUIVALENCES','read_only_dwh_proof':{'path':readback.relative_to(ROOT).as_posix(),'sha256':sha(readback)},'reviewed_variants':LABELS,'published_name_bridges':{e:{k:r[k]for k in ['source_sha256','source_page','source_year','source_waterbody_label']}for e,r in bridges.items()},'scope_membership':proof['scope_membership'],'canonical_source_metadata':{e:entities[e]['metadata']for e in LABELS},'rule':'Exact listed publication variants only; expanded lake/reservoir abbreviations and source-published parenthetical equivalences. Explicit section-year suffix affects data year, not entity. No station, location epoch, datum or sector identity merge.'}
    write(out/'identity-qualification.json',qualification);mapped=[]
    for r in rows:
        entity=reviewed_identity(r['source_waterbody_label']);whole=r['sector_label']=='Весь водоем'
        mapped.append({'candidate_id':r['candidate_id'],'source_sha256':r['source_sha256'],'source_page':r['source_page'],'source_waterbody_label':r['source_waterbody_label'],'sector_label':r['sector_label'],'canonical_entity_id':entity if whole else None,'parent_waterbody_canonical_entity_id':entity,'spatial_statistic_scope':'WHOLE_WATERBODY'if whole else'SOURCE_NAMED_SECTOR','identity_status':'REVIEWED_EXACT_SOURCE_NAME'if entity else'IDENTITY_REVIEW_REQUIRED','qualification_sha256':sha(out/'identity-qualification.json'),'dwh_eligible':False})
    (out/'candidate-identity-supplement.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n'for r in mapped),encoding='utf8')
    result={'status':'VERIFIED_IDENTITY_SUPPLEMENT_NOT_DWH_LOAD','inputs':inputs,'records':len(mapped),'whole_waterbody_canonical_records':sum(r['canonical_entity_id']is not None for r in mapped),'sector_parent_links':sum(r['canonical_entity_id']is None and r['parent_waterbody_canonical_entity_id']is not None for r in mapped),'unresolved':sum(r['parent_waterbody_canonical_entity_id']is None for r in mapped),'artifacts':[{'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)}for p in out.iterdir()]}
    write(out/'manifest.json',result);print(json.dumps({k:v for k,v in result.items()if k not in ('inputs','artifacts')}))
if __name__=='__main__':main()
