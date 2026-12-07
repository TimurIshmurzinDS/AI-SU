"""Versioned, bounded wrapper around the existing public Shiny hydro adapter.

No DWH writes; immutable reviewed station identities are reused explicitly.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import importlib.util
import io
import os
import json
from datetime import date, datetime, timezone
from pathlib import Path
import uuid

PROJECT=Path(__file__).resolve().parents[3]
BASELINE=Path('output/basin-coverage/geoai-20261117/kazhydromet-hydro')
NAMESPACE=Path('AI-For-Energy-parser/storage/orchestration/hydro-refresh-runs')
spec=importlib.util.spec_from_file_location('_reviewed_hydro_decoder',PROJECT/'scripts/acquire_kazhydromet_hydro_history.py')
legacy=importlib.util.module_from_spec(spec)
spec.loader.exec_module(legacy)


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def validate_period(start,end):
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a>b or (b-a).days>=366 or b>date.today():raise ValueError('Expected nonfuture ordered inclusive period of at most366days')
    return a.isoformat(),b.isoformat()


def safe_output(root,path):
    root=Path(root).resolve();path=Path(path).resolve()
    allowed=(root/NAMESPACE).resolve()
    if not path.is_relative_to(allowed) or path==allowed:raise ValueError('Output must be a named version inside hydro-refresh-runs')
    return path


def write_plan(folder,plan):
    path=Path(folder)/'request-plan.json'
    if path.exists():
        if legacy.read(path)!=plan:raise ValueError('Existing run belongs to a different period, identity snapshot or adapter')
    else:immutable_json(path,plan)


def immutable_write(path,content):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if path.read_bytes()!=content:raise ValueError('Immutable output conflict: '+path.name)
        return
    temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.partial')
    temporary.write_bytes(content)
    try:
        try:os.link(temporary,path)
        except FileExistsError:
            if path.read_bytes()!=content:raise ValueError('Immutable output conflict: '+path.name)
    finally:temporary.unlink()


def immutable_json(path,value):
    immutable_write(path,json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf8'))


def station_request(code,period,first):
    data={'basin_1':'BALHASH-ALAKOL','basin_2':'BALHASH-ALAKOL','basin_3':'BALHASH-ALAKOL',
          'dates_1:shiny.date':list(period),'dates_2:shiny.date':list(period),'site_1':str(code),'site_2':str(code)}
    for name in ['table_1','table_2','moreControl_1','moreControl_2']:data['.clientdata_output_'+name+'_hidden']=False
    return {'method':'init' if first else 'update','data':data}


def validate_response(raw,code,period):
    if raw.get('station_code')!=str(code) or raw.get('requested_period')!=list(period):raise ValueError('Raw response cache station/period mismatch')
    values={};errors={}
    for frame in raw['frames']:
        for message in legacy.decode_frame(frame):
            values.update(message.get('values',{}));errors.update(message.get('errors',{}))
    if errors:raise ValueError('Provider errors retained; response is not a verified reusable cache')
    result=[]
    for table,parameter in [('table_1','water_level'),('table_2','discharge')]:
        if table not in values:raise ValueError('Missing source table')
        widget=values[table]
        if not isinstance(widget,dict) or not isinstance(widget.get('x'),dict) or not isinstance(widget['x'].get('data'),list):raise ValueError('Malformed/null source table is not verified empty data')
        rows=legacy.decode_columns(widget['x']['data'],code,parameter)
        if any(not period[0]<=r['date']<=period[1] for r in rows):raise ValueError('Source returned rows outside requested period')
        result.extend(rows)
    keys=[(r['station_code'],r['date'],r['parameter']) for r in result]
    if len(keys)!=len(set(keys)):raise ValueError('Duplicate observation keys; source conflict requires review')
    return result


def persist_response(folder,code,raw,period):
    try:validate_response(raw,code,period)
    except Exception as exc:
        contents=json.dumps(raw,sort_keys=True,ensure_ascii=False).encode('utf8')
        target=Path(folder)/'quarantine'/f'{code}-{hashlib.sha256(contents).hexdigest()}.json'
        immutable_json(target,{'raw_response':raw,'validation_error':str(exc)})
        raise
    path=Path(folder)/'raw'/f'{code}.json';immutable_json(path,raw)
    immutable_json(path.with_suffix('.source.json'),{'sha256':digest(path),'station_code':code,'requested_period':list(period),'source_url':legacy.URL})


async def receive_station(socket,timeout=120):
    return await asyncio.wait_for(legacy.receive(socket,{'table_1','table_2'}),timeout=timeout)


def reviewed_stations(root,codes,scope_manifest=None):
    root=Path(root);manifest_path=root/BASELINE/'manifest.json';manifest=legacy.read(manifest_path)
    if scope_manifest is not None:
        scope_manifest=Path(scope_manifest)
        if not scope_manifest.is_absolute():scope_manifest=root/scope_manifest
    station_proof=next(a for a in manifest['artifacts'] if a['role']=='all_station_outcome_ledger')
    station_path=root/station_proof['path']
    if digest(station_path)!=station_proof['sha256']:raise ValueError('Reviewed station snapshot SHA mismatch')
    boundary=root/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    if digest(boundary)!=manifest['boundary_sha256']:raise ValueError('Reviewed boundary changed')
    candidates={str(s['station_code']):s for s in legacy.read(station_path) if s['scope_status']=='REVIEWED_CONNECTED_DRAINAGE' and s.get('canonical_entity_id')}
    extra_proofs=[]
    selected_boundary=manifest['boundary_sha256']
    if scope_manifest is not None:
        from scripts.basin_analysis_scope import load_analysis_scope
        checked=load_analysis_scope(scope_manifest)
        if checked['scope_id']!='balkhash-alakol-kz-v1':raise ValueError('Unsupported hydro management scope')
        selected_boundary=checked['boundary_sha256']
        extra_proofs=[{'path':Path(scope_manifest).resolve().relative_to(root).as_posix(),'sha256':digest(Path(scope_manifest))}]
        for station in legacy.read(station_path):
            if station['source_basin']=='BALHASH-ALAKOL' and station.get('canonical_entity_id') and station['station_code'] not in candidates:
                candidates[station['station_code']]={**station,'scope_status':'REVIEWED_WATER_MANAGEMENT_BASIN'}
    selected=set(codes) if codes else set(candidates)
    if not selected or not selected<=set(candidates):raise ValueError('Only immutable reviewed connected station codes are allowed')
    proofs=[{'path':manifest_path.relative_to(root).as_posix(),'sha256':digest(manifest_path)},station_proof]+extra_proofs
    return [candidates[c] for c in sorted(selected)],selected_boundary,proofs


async def acquire(folder,plan):
    import websockets
    period=tuple(plan['requested_period']);pending=[]
    for station in plan['stations']:
        code=station['station_code'];path=folder/'raw'/f'{code}.json';proof=path.with_suffix('.source.json')
        if path.exists():
            if not proof.exists() or legacy.read(proof)['sha256']!=digest(path):raise ValueError('Incomplete or modified station cache')
            validate_response(legacy.read(path),code,period)
        else:pending.append(code)
    if not pending:return
    uri='ws://ecodata.kz:3838/app_hydro/__sockjs__/123/'+uuid.uuid4().hex+'/websocket'
    async with websockets.connect(uri,origin='http://ecodata.kz:3838',proxy=None,max_size=32*1024*1024,open_timeout=20) as socket:
        opening=await asyncio.wait_for(socket.recv(),timeout=20)
        if opening!='o':raise ValueError('Unexpected SockJS opening frame')
        await socket.send(json.dumps(['0|o|']))
        for number,code in enumerate(pending):
            request=station_request(code,period,number==0)
            await socket.send(json.dumps(['0|m|'+json.dumps(request)]))
            frames,_,errors=await receive_station(socket)
            raw={'source_url':legacy.URL,'station_code':code,'requested_period':list(period),'request':request,
                 'retrieved_at':datetime.now(timezone.utc).isoformat(),'frames':frames,'errors':errors}
            persist_response(folder,code,raw,period)


def normalize(folder,plan,project_root=PROJECT):
    folder=Path(folder);output=folder/'normalized';output.mkdir(exist_ok=True)
    path=output/'observations.csv';rows=[];sources=[];outcomes=[]
    for station in plan['stations']:
        code=station['station_code'];rawpath=folder/'raw'/f'{code}.json'
        if not rawpath.exists():raise ValueError('Missing station response; downloads require explicit opt-in')
        proof=rawpath.with_suffix('.source.json')
        if not proof.exists() or legacy.read(proof)['sha256']!=digest(rawpath):raise ValueError('Station response SHA mismatch or missing proof')
        records=validate_response(legacy.read(rawpath),code,tuple(plan['requested_period']))
        source_sha=digest(rawpath)
        sources.append({'path':rawpath.relative_to(project_root).as_posix(),'sha256':source_sha,'station_code':code,'source_url':legacy.URL})
        for row in records:row.update(canonical_entity_id=station['canonical_entity_id'],scope_status=station['scope_status'],raw_response_sha256=source_sha)
        rows.extend(records);outcomes.append({'station_code':code,'rows':len(records),'canonical_entity_id':station['canonical_entity_id']})
    fields=['station_code','date','parameter','value','source_value','source_flag','unit','datum','canonical_entity_id','scope_status','raw_response_sha256']
    stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(rows)
    immutable_write(path,stream.getvalue().encode('utf8'))
    result={'status':'LOCAL_VERSIONED_PUBLICATION_NOT_DWH','requested_period':plan['requested_period'],
            'actual_period':[min(r['date'] for r in rows),max(r['date'] for r in rows)] if rows else [],
            'boundary_sha256':plan['boundary_sha256'],'station_outcomes':outcomes,'observations':len(rows),
            'numeric_observations':sum(r['value'] is not None for r in rows),'sources':sources,'reviewed_identity_proofs':plan['reviewed_proofs'],
            'artifacts':[{'path':path.relative_to(project_root).as_posix(),'sha256':digest(path)}],'dwh_applied':False,
            'limitations':['Only requested reviewed station snapshot; not all basin or China gauges.','Level datum is local station zero; no conversion to absolute altitude.','No gap filling; provider nulls and source flags retained.','Requires separate validated typed import; no automatic canonical identity creation.']}
    if plan.get('scope_manifest'):
        result['scope_manifest']=plan['scope_manifest']
        result['observation_boundaries']=plan['observation_boundaries']
        result['observation_station_groups']={s['station_code']:s['scope_status'] for s in plan['stations']}
    immutable_json(output/'manifest.json',result);return result


def run(start,end,output,codes=None,allow_download=False,normalize_cached=False,scope_manifest=None):
    if scope_manifest is not None:
        scope_manifest=Path(scope_manifest)
        if not scope_manifest.is_absolute():scope_manifest=PROJECT/scope_manifest
    period=validate_period(start,end);folder=safe_output(PROJECT,output)
    stations,boundary_sha,proofs=reviewed_stations(PROJECT,codes,scope_manifest)
    plan={'source_url':legacy.URL,'requested_period':list(period),'stations':stations,'boundary_sha256':boundary_sha,
          'reviewed_proofs':proofs,'adapter_sha256':digest(PROJECT/'scripts/acquire_kazhydromet_hydro_history.py'),
          'wrapper_sha256':digest(Path(__file__)),'dwh_applied':False}
    if scope_manifest is not None:
        plan['scope_manifest']={'path':Path(scope_manifest).resolve().relative_to(PROJECT).as_posix(),'sha256':digest(Path(scope_manifest))}
        plan['observation_boundaries']={'REVIEWED_CONNECTED_DRAINAGE':legacy.read(PROJECT/BASELINE/'manifest.json')['boundary_sha256'],'REVIEWED_WATER_MANAGEMENT_BASIN':boundary_sha}
    write_plan(folder,plan)
    if allow_download or normalize_cached:
        from .full_run import RunLock
        with RunLock(PROJECT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
            receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
            try:
                if allow_download:asyncio.run(acquire(folder,plan))
                result=normalize(folder,plan)
                immutable_json(receipt,{'status':'SUCCEEDED','network_allowed':allow_download,'manifest_sha256':digest(folder/'normalized/manifest.json'),'request_plan_sha256':digest(folder/'request-plan.json'),'observations':result['observations'],'dwh_applied':False})
                return dict(result,receipt_path=str(receipt))
            except Exception as exc:
                immutable_json(receipt,{'status':'FAILED','error_type':type(exc).__name__,'message':str(exc),'dwh_applied':False})
                raise
    return {'status':'PLANNED','requested_period':list(period),'stations':len(stations),'output':str(folder),'network_used':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--start',required=True);p.add_argument('--end',required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--station-code',action='append')
    p.add_argument('--allow-download',action='store_true');p.add_argument('--normalize-cached',action='store_true');args=p.parse_args()
    print(json.dumps(run(args.start,args.end,args.output,args.station_code,args.allow_download,args.normalize_cached)))


def register_hydro_refresh_command(app):
    import typer
    @app.command('basin-hydro-refresh')
    def hydro_refresh(start:str=typer.Option(...,'--start'),end:str=typer.Option(...,'--end'),
                      output:Path=typer.Option(...,'--output'),station_code:list[str]=typer.Option([],'--station-code'),
                      apply:bool=typer.Option(False,'--apply'),allow_download:bool=typer.Option(False,'--allow-download')):
        if allow_download and not apply:raise typer.BadParameter('--allow-download requires --apply')
        try:result=run(start,end,output,station_code,allow_download,apply)
        except Exception as exc:
            from .basin_profile import redact
            typer.echo(json.dumps({'status':'FAILED','error':redact(str(exc))}));raise typer.Exit(1) from exc
        typer.echo(json.dumps({k:result[k] for k in ('status','requested_period','observations','numeric_observations','network_used','output','receipt_path') if k in result}))


if __name__=='__main__':main()
