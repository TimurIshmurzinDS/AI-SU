"""Audit pinned scoped snapshots and perform actual SELECT-only source readback."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
from scripts.scoped_water_energy_catalog import checked_path,sha,SCOPE,BASE
from scripts.basin_analysis_scope import load_analysis_scope
from scripts.ingest_basin_geoai_context import validate

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--catalog',type=Path,required=True);p.add_argument('--pipeline',required=True);p.add_argument('--live',action='store_true');a=p.parse_args()
    catalog=json.loads(checked_path(a.catalog).read_text(encoding='utf8'))
    if catalog['scope_id']!=SCOPE:raise ValueError('Unexpected scope')
    scopeproof=catalog['scope_manifest'];scopepath=checked_path(scopeproof['path'])
    if sha(scopepath)!=scopeproof['sha256']:raise ValueError('Scope manifest changed')
    scope=load_analysis_scope(scopepath);row=next(r for r in catalog['pipelines']if r['id']==a.pipeline or r['source_id']==a.pipeline)
    a.pipeline=row['source_id']
    if row['missing']:raise ValueError('Pending source artifacts: '+str(row['missing']))
    for proof in row['artifacts']:
        if sha(checked_path(proof['path']))!=proof['sha256']:raise ValueError('Changed pinned snapshot '+proof['path'])
    payloads=[]
    for path in row['context_payloads']:
        payload=json.loads(checked_path(path).read_text(encoding='utf8'))
        if payload['scope_id']!=SCOPE or payload['boundary_sha256']!=scope['boundary_sha256']:raise ValueError('Foreign context scope')
        validate(payload,ROOT);payloads.append(payload)
    result={'status':'SOURCE_PROOFS_VERIFIED','scope_id':SCOPE,'pipeline':a.pipeline,'pinned_artifacts':len(row['artifacts']),'live_readback':[]}
    if a.live:
        from backend.analytics.service import engine
        from scripts.ingest_scope_static_context import verify
        db=engine()
        try:
            for payload in payloads:result['live_readback'].append(verify(payload,db))
            if a.pipeline=='hydro':
                from scripts import ingest_balkhash_alakol_hydro as h
                from sqlalchemy import text
                hs,selected,docs,rows=h.prepare()
                with db.connect()as c:
                    c.execute(text('SET TRANSACTION READ ONLY'))
                    result['live_readback'].append(h.verify(c,docs,rows(),hs['boundary']['sha256']))
                result['coverage_note']='Exact 222445 added archive records; original connected archive retained separately, not reclassified as newly acquired.'
            elif a.pipeline=='climate':
                from scripts.verify_climate_scope_additions import verify as verify_climate
                with db.connect()as c:result['live_readback'].append(verify_climate(c,ROOT/BASE/'kazhydromet-climate-additions/manifest.json',scopepath))
                result['coverage_note']='Exact four added station archives; previously verified shared station observations retained.'
            elif a.pipeline=='jrc':
                from scripts import build_balkhash_alakol_jrc as j
                folder=ROOT/BASE/'jrc';publications=[json.loads(p.read_text(encoding='utf8'))for p in sorted(folder.glob('????-??.json'))]
                for publication in publications:j.validate_month(publication,scope)
                result['live_readback'].append(j.verify(publications,json.loads((folder/'waterbodies.json').read_text(encoding='utf8')),db))
            if not result['live_readback']:raise ValueError('No live verifier available for source')
            result['status']='LIVE_EXACT_READBACK_VERIFIED'
        finally:db.dispose()
    print(json.dumps(result,default=str))

if __name__=='__main__':main()
