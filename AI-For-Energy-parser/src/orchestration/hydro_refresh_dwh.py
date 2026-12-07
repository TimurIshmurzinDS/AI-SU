"""Clean, immutable DWH integration for reviewed basin-hydro-refresh publications.

Default is an offline input audit. --apply commits only after in-transaction exact
readback and zero-insert replay. --verify-only performs a fresh read-only check.
"""
from __future__ import annotations
import argparse,csv,json,math,os,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from . import kazhydromet_hydro_refresh as refresh
from .full_run import RunLock
from .basin_profile import redact

ROOT=refresh.PROJECT
sys.path.insert(0,str(ROOT))
from scripts import ingest_kazhydromet_hydro_archive as loader
from scripts import verify_kazhydromet_hydro_archive as verifier

FIELDS=['station_code','date','parameter','value','source_value','source_flag','unit','datum','canonical_entity_id','scope_status','raw_response_sha256']

def validate_clean_rows(actual,expected):
    def canonical(rows):return [{k:'' if v is None else str(v) for k,v in r.items()} for r in rows]
    if canonical(actual)!=canonical(expected):raise ValueError('Normalized rows differ from independently decoded raw source')
    for row in expected:
        raw=row.get('source_value')
        if raw in (None,'','NA','NaN'):continue
        try:
            if isinstance(raw,bool) or not math.isfinite(float(raw)):raise ValueError()
        except (TypeError,ValueError):raise ValueError('Invalid source numeric token requires review, not an inferred NULL')
    return actual

def verified_input(folder,root=ROOT):
    root=Path(root).resolve();folder=refresh.safe_output(root,folder)
    planpath=folder/'request-plan.json';manifestpath=folder/'normalized/manifest.json'
    plan=loader.read(planpath);manifest=loader.read(manifestpath)
    period=refresh.validate_period(*plan['requested_period'])
    codes=[s['station_code'] for s in plan['stations']]
    if len(codes)!=len(set(codes)):raise ValueError('Duplicate station identities')
    scopeproof=plan.get('scope_manifest')
    scopepath=root/scopeproof['path'] if scopeproof else None
    if scopeproof and loader.digest(scopepath)!=scopeproof['sha256']:raise ValueError('Scope manifest changed')
    reviewed,boundary,proofs=refresh.reviewed_stations(root,codes,scopepath)
    if plan['stations']!=reviewed or plan['reviewed_proofs']!=proofs:raise ValueError('Reviewed identity proof mismatch')
    if scopeproof:
        expected_boundaries={'REVIEWED_CONNECTED_DRAINAGE':loader.read(root/refresh.BASELINE/'manifest.json')['boundary_sha256'],'REVIEWED_WATER_MANAGEMENT_BASIN':boundary}
        if plan.get('observation_boundaries')!=expected_boundaries:raise ValueError('Observation origin boundaries mismatch')
        if manifest.get('scope_manifest')!=scopeproof or manifest.get('observation_boundaries')!=plan.get('observation_boundaries'):
            raise ValueError('Observation scope-origin proof mismatch')
        if manifest.get('observation_station_groups')!={s['station_code']:s['scope_status'] for s in reviewed}:raise ValueError('Station observation group mismatch')
    if plan['boundary_sha256']!=boundary or manifest['boundary_sha256']!=boundary:raise ValueError('Boundary mismatch')
    if manifest['reviewed_identity_proofs']!=proofs:raise ValueError('Manifest identity proofs mismatch')
    if manifest['requested_period']!=list(period):raise ValueError('Manifest period mismatch')
    if plan['source_url']!=loader.URL:raise ValueError('Unexpected provider URL')
    adapter=root/'scripts/acquire_kazhydromet_hydro_history.py'
    if plan['adapter_sha256']!=loader.digest(adapter):raise ValueError('Decoder version changed; explicit migration required')
    if manifest.get('status')!='LOCAL_VERSIONED_PUBLICATION_NOT_DWH':raise ValueError('Unexpected publication status')
    csvpath=folder/'normalized/observations.csv'
    expected_artifact={'path':csvpath.relative_to(root).as_posix(),'sha256':loader.digest(csvpath)}
    if manifest['artifacts']!=[expected_artifact]:raise ValueError('Normalized CSV proof mismatch')
    sources=[];expected=[];outcomes=[];input_proofs=[{'path':p.relative_to(root).as_posix(),'sha256':loader.digest(p)} for p in (planpath,manifestpath,csvpath,adapter)]
    for station in reviewed:
        code=station['station_code'];rawpath=folder/'raw'/f'{code}.json';proofpath=rawpath.with_suffix('.source.json')
        raw=loader.read(rawpath);proof=loader.read(proofpath);sha=loader.digest(rawpath)
        if proof!={'sha256':sha,'station_code':code,'requested_period':list(period),'source_url':loader.URL}:raise ValueError('Raw response source proof mismatch')
        if raw.get('source_url')!=loader.URL:raise ValueError('Raw response provider mismatch')
        request=raw.get('request',{}).get('data',{})
        for suffix in ('1','2'):
            if request.get('site_'+suffix)!=code or request.get('dates_'+suffix+':shiny.date')!=list(period):raise ValueError('Raw request station or period mismatch')
        records=refresh.validate_response(raw,code,period)
        for row in records:
            row.update(canonical_entity_id=station['canonical_entity_id'],scope_status=station['scope_status'],raw_response_sha256=sha)
        expected.extend(records)
        outcomes.append({'station_code':code,'rows':len(records),'canonical_entity_id':station['canonical_entity_id']})
        sources.append({'path':rawpath.relative_to(root).as_posix(),'sha256':sha,'station_code':code,'source_url':loader.URL})
        input_proofs.extend({'path':p.relative_to(root).as_posix(),'sha256':loader.digest(p)} for p in (rawpath,proofpath))
    if sources!=manifest['sources'] or outcomes!=manifest['station_outcomes']:raise ValueError('Source or station outcome ledger mismatch')
    with csvpath.open(encoding='utf8',newline='') as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=FIELDS:raise ValueError('Unexpected normalized CSV schema')
        rows=list(reader)
    validate_clean_rows(rows,expected)
    keys=[(r['station_code'],r['parameter'],r['date']) for r in rows]
    if len(keys)!=len(set(keys)):raise ValueError('Duplicate source observations')
    for row in rows:
        observation_boundary=manifest.get('observation_boundaries',{}).get(row['scope_status'],boundary)
        observation_scope='balkhash-alakol-kz-v1' if row['scope_status']=='REVIEWED_WATER_MANAGEMENT_BASIN' else None
        if loader.observation_payload(row,{k:k for k in loader.UNITS},observation_boundary,reviewed_scope=observation_scope) is None:raise ValueError('Unreviewed observation rejected')
    actual_period=[min(r['date'] for r in rows),max(r['date'] for r in rows)] if rows else []
    if (manifest['observations']!=len(rows) or manifest['numeric_observations']!=sum(r['value']!='' for r in rows) or manifest['actual_period']!=actual_period):raise ValueError('Manifest counts/actual period mismatch')
    input_proofs.extend(proofs)
    input_proofs.extend({'path':p.relative_to(ROOT).as_posix(),'sha256':loader.digest(p)} for p in [Path(__file__),Path(loader.__file__),Path(verifier.__file__),Path(refresh.__file__)])
    return manifest,sources,rows,input_proofs

def observation_groups(documents,rows,boundary,manifest):
    if not manifest or not manifest.get('observation_boundaries'):return [(documents,rows,boundary,None)]
    result=[]
    for status,sha in manifest['observation_boundaries'].items():
        codes={code for code,value in manifest['observation_station_groups'].items() if value==status}
        if not codes:continue
        result.append(([d for d in documents if d['station_code'] in codes],[r for r in rows if r['station_code'] in codes],sha,'balkhash-alakol-kz-v1' if status=='REVIEWED_WATER_MANAGEMENT_BASIN' else None))
    if sum(len(g[1]) for g in result)!=len(rows):raise ValueError('Unassigned observation scope group')
    return result

def verify_grouped(connection,documents,rows,boundary,manifest=None):
    if not manifest or not manifest.get('observation_boundaries'):return verifier.verify_database(connection,documents,iter(rows),boundary)
    if connection.dialect.name=='postgresql':
        from sqlalchemy import text
        connection.execute(text('SET TRANSACTION READ ONLY'))
    return {'groups':[verifier.verify_database(connection,docs,iter(values),sha,set_read_only=False,reviewed_scope=scope) for docs,values,sha,scope in observation_groups(documents,rows,boundary,manifest)],'read_only':True}

def apply_transaction(connection,documents,rows,boundary,manifest=None):
    if manifest and manifest.get('observation_boundaries'):
        groups=[]
        for docs,values,sha,scope in observation_groups(documents,rows,boundary,manifest):
            first=loader.ingest(connection,docs,iter(values),sha,reviewed_scope=scope)
            replay=loader.ingest(connection,docs,iter(values),sha,reviewed_scope=scope)
            if any(replay[k] for k in ('inserted_documents','inserted_observations','inserted_provenance')):raise ValueError('Grouped replay inserted records')
            readback=verifier.verify_database(connection,docs,iter(values),sha,set_read_only=False,reviewed_scope=scope)
            groups.append({'ingestion':first,'replay':replay,'readback':readback})
        return {'observation_scope_groups':groups}

    first=loader.ingest(connection,documents,iter(rows),boundary)
    replay=loader.ingest(connection,documents,iter(rows),boundary)
    if any(replay[k] for k in ('inserted_documents','inserted_observations','inserted_provenance')):raise ValueError('Idempotency replay inserted records')
    readback=verifier.verify_database(connection,documents,iter(rows),boundary,set_read_only=False)
    return {'ingestion':first,'replay':replay,'readback':readback}

def database_engine(env,host,port):
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env',override=False)
    raw=os.environ.get(env)
    if not raw:raise ValueError('Requested database URL environment variable not configured')
    url=make_url(raw)
    if host:url=url.set(host=host)
    if port:url=url.set(port=port)
    return create_engine(url,connect_args={'connect_timeout':8} if url.get_backend_name()=='postgresql' else {})

def run(folder,*,apply=False,verify_only=False,database_url_env='DWH_DATABASE_URL',db_host=None,db_port=None):
    if apply and verify_only:raise ValueError('Choose apply or verify-only')
    folder=refresh.safe_output(ROOT,folder)
    with RunLock(ROOT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        receipt=folder/'dwh-attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex+'.json')
        result={'status':'STARTED','applied':False,'receipt_path':receipt.relative_to(ROOT).as_posix()};committed=False
        try:
            manifest,documents,rows,proofs=verified_input(folder)
            result.update(requested_period=manifest['requested_period'],actual_period=manifest['actual_period'],station_outcomes=manifest['station_outcomes'],observations=len(rows),numeric_observations=manifest['numeric_observations'],input_proofs=proofs,source_id=loader.SOURCE,scope='REVIEWED_PROVIDER_CODES_ONLY',source_nulls_preserved=True,legacy_observations_updated=False)
            if apply or verify_only:
                engine=database_engine(database_url_env,db_host,db_port)
                try:
                    if apply:
                        with engine.begin() as connection:
                            result.update(apply_transaction(connection,documents,rows,manifest['boundary_sha256'],manifest))
                        committed=True;result['applied']=True
                    with engine.connect() as connection:
                        result['persisted_readback']=verify_grouped(connection,documents,rows,manifest['boundary_sha256'],manifest)
                finally:engine.dispose()
                result['status']='APPLIED_VERIFIED' if apply else 'PERSISTED_VERIFIED'
            else:result.update(status='OFFLINE_CLEAN_VERIFIED',database_conflicts_checked=False)
            refresh.immutable_json(receipt,result)
            return result
        except Exception as exc:
            result.update(status='COMMITTED_READBACK_FAILED' if committed else 'FAILED_NO_COMMIT',applied=committed,error=redact(str(exc)),error_type=type(exc).__name__)
            refresh.immutable_json(receipt,result)
            raise

def register_command(app):
    import typer
    @app.command('basin-hydro-ingest')
    def command(run_folder:Path=typer.Option(...,'--run-folder'),apply:bool=typer.Option(False,'--apply'),verify_only:bool=typer.Option(False,'--verify-only'),database_url_env:str=typer.Option('DWH_DATABASE_URL','--database-url-env'),db_host:str=typer.Option(None,'--db-host'),db_port:int=typer.Option(None,'--db-port')):
        try:result=run(run_folder,apply=apply,verify_only=verify_only,database_url_env=database_url_env,db_host=db_host,db_port=db_port)
        except Exception as exc:
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}));raise typer.Exit(1) from exc
        typer.echo(json.dumps({k:result[k] for k in ('status','applied','observations','receipt_path')}))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run-folder',type=Path,required=True)
    group=p.add_mutually_exclusive_group();group.add_argument('--apply',action='store_true');group.add_argument('--verify-only',action='store_true')
    p.add_argument('--database-url-env',default='DWH_DATABASE_URL');p.add_argument('--db-host');p.add_argument('--db-port',type=int)
    args=p.parse_args();folder=args.run_folder;del args.run_folder
    try:result=run(folder,**vars(args))
    except Exception as exc:print(json.dumps({'status':'FAILED','error':redact(str(exc))}));raise SystemExit(1)
    print(json.dumps({k:result[k] for k in ('status','applied','observations','receipt_path')}))

if __name__=='__main__':main()
