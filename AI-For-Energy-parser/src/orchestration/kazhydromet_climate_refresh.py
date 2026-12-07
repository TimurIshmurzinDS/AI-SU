"""Bounded versioned daily meteorology, using reviewed Kazhydromet identities."""
from pathlib import Path
from datetime import date,datetime,timezone
import csv,io,json,sys,subprocess,uuid
from collections import Counter
PROJECT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(PROJECT))
from .kazhydromet_hydro_refresh import immutable_json,immutable_write,digest,validate_period
from scripts.build_basin_climate import PARAMETERS,numeric_value
BASE=PROJECT/'output/basin-coverage/geoai-20261117/kazhydromet-climate'
NAMESPACE=PROJECT/'AI-For-Energy-parser/storage/orchestration/climate-refresh-runs'


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))


def validate_rows(rows,headers,expected,name,period):
    if list(headers)!=list(expected):raise ValueError('Source columns changed')
    result=[];seen=set()
    for raw in rows:
        row=list(raw)
        if len(row)!=len(expected) or row[0]!=name:raise ValueError('Source station/column identity mismatch')
        day=row[1].date() if isinstance(row[1],datetime) else date.fromisoformat(str(row[1]))
        day=day.isoformat()
        if not period[0]<=day<=period[1] or day in seen:raise ValueError('Out-of-period or duplicate station day')
        seen.add(day);row[1]=day;result.append(row)
    return result


def scope_station_groups(scope_manifest,codes):
    from scripts.basin_analysis_scope import load_analysis_scope
    from shapely.geometry import shape
    path=Path(scope_manifest);path=path if path.is_absolute() else PROJECT/path
    scope=load_analysis_scope(path);groups=[];available=set()
    for base in [BASE,PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions']:
        manifest=read(base/'manifest.json');p=base/'basin-meteo-stations.geojson'
        if digest(p)!=manifest['artifacts'][p.name]['sha256']:raise ValueError('Reviewed station geometry changed')
        group={f['properties']['station_id'] for f in read(p)['features'] if scope['basin'].covers(shape(f['geometry']))}
        if available & group:raise ValueError('Duplicate archive station identity')
        available.update(group);groups.append(group)
    requested=set(codes) if codes else available
    if not requested or requested-available:raise ValueError('Unknown station within reviewed scope')
    return [sorted(group & requested) for group in groups if group & requested]


def prepare(start,end,codes,scope_manifest=None):
    base=BASE
    if scope_manifest:
        groups=scope_station_groups(scope_manifest,codes)
        if len(groups)!=1:raise ValueError('Mixed canonical archive groups require grouped refresh')
        codes=groups[0]
        if codes[0] in {'4568210','4608150','4678290','4718160'}:base=PROJECT/'output/basin-coverage/balkhash-alakol-kz-20261118/kazhydromet-climate-additions'
    period=validate_period(start,end);manifest=read(base/'manifest.json')
    paths=['basin-meteo-stations.geojson','station-request-plan.json','parameters.json']
    for name in paths:
        if digest(base/name)!=manifest['artifacts'][name]['sha256']:raise ValueError('Reviewed climate identity proof changed')
    features=read(base/paths[0])['features'];bycode={f['properties']['station_id']:f for f in features}
    if len(bycode)!=(38 if base==BASE else 4):raise ValueError('Expected reviewed38station snapshot')
    codes=sorted(set(codes or bycode))
    if not codes or set(codes)-set(bycode):raise ValueError('Unknown reviewed station code')
    boundary=PROJECT/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    if base!=BASE:
        from scripts.basin_analysis_scope import load_analysis_scope
        resolved=Path(scope_manifest);resolved=resolved if resolved.is_absolute() else PROJECT/resolved
        analysis=load_analysis_scope(resolved);boundary=analysis['boundary_path']
    if digest(boundary)!=manifest['boundary_sha256']:raise ValueError('Reviewed boundary changed')
    specs=read(base/'parameters.json')
    if [(p['parameter_id'],p['unit']) for p in specs]!=PARAMETERS:raise ValueError('Parameter definitions changed')
    # First two source headers are read from an immutable verified historical export.
    import openpyxl
    source=manifest['sources'][0];path=PROJECT/source['local_path']
    if digest(path)!=source['sha256']:raise ValueError('Historical header source changed')
    book=openpyxl.load_workbook(path,read_only=True,data_only=True)
    try:headers=list(next(book['Data'].iter_rows(values_only=True)))
    finally:book.close()
    if len(headers)!=25 or headers[2:]!=[s['source_column'] for s in specs]:raise ValueError('Reviewed headers do not match parameters')
    plan={'requested_start':period[0],'requested_end':period[1],'stations':[bycode[c]['properties'] for c in codes],
          'features':[bycode[c] for c in codes],'expected_headers':headers,'parameters':specs,'boundary_sha256':manifest['boundary_sha256'],
          'request_parameters':sorted(source['requested_inputs']['parameters']),
          'source_url':'http://ecodata.kz:3838/dm_climat_ru/','reviewed_proofs':[{'path':p.relative_to(PROJECT).as_posix(),'sha256':digest(p)} for p in [base/'manifest.json',boundary,*[base/n for n in paths],path]],
          'adapter_proofs':[{'path':p.relative_to(PROJECT).as_posix(),'sha256':digest(p)} for p in [Path(__file__),PROJECT/'scripts/harvest_basin_climate_refresh.mjs',PROJECT/'scripts/ingest_kazhydromet_climate.py',PROJECT/'scripts/build_basin_climate.py',PROJECT/'scripts/climate_export_identity.mjs',Path(__file__).with_name('kazhydromet_hydro_refresh.py'),PROJECT/'scripts/acquire_kazhydromet_hydro_history.py']]}
    if scope_manifest:
        resolved=Path(scope_manifest);resolved=resolved if resolved.is_absolute() else PROJECT/resolved
        plan['request_scope_manifest']=resolved.relative_to(PROJECT).as_posix();plan['request_scope_manifest_sha256']=digest(resolved)
        plan['reviewed_proofs'].append({'path':plan['request_scope_manifest'],'sha256':digest(resolved)})
        helper=PROJECT/'scripts/basin_analysis_scope.py';plan['adapter_proofs'].append({'path':helper.relative_to(PROJECT).as_posix(),'sha256':digest(helper)})
        if base!=BASE:plan.update(scope_id=manifest['scope_id'],scope_manifest_sha256=digest(resolved),canonical_scope_manifest=plan['request_scope_manifest'])
    return plan


def normalize(folder,plan):
    import openpyxl
    out=folder/'normalized';receipts=[];coverage=[];counts=Counter();days=0
    wide=io.StringIO(newline='');long=io.StringIO(newline='');wc=csv.writer(wide);lc=csv.writer(long)
    wc.writerow(['station_id','date','source_sha256']+[p[0] for p in PARAMETERS]);lc.writerow(['station_id','date','parameter_id','value','unit','raw_value','source_sha256'])
    for station in plan['stations']:
        code=station['station_id'];proof=read(folder/'raw'/(code+'.source.json'));path=(PROJECT/proof['local_path']).resolve();inputs=proof['requested_inputs']
        if not path.is_relative_to((folder/'raw').resolve()) or digest(path)!=proof['sha256'] or proof['station_id']!=code or inputs['dates']!=[plan['requested_start'],plan['requested_end']] or inputs['station']!=[code] or inputs['type']!='dd' or sorted(inputs['parameters'])!=plan['request_parameters'] or proof['source_url']!=plan['source_url']:raise ValueError('Cached request/source mismatch')
        book=openpyxl.load_workbook(path,read_only=True,data_only=True)
        try:
            rows=book['Data'].iter_rows(values_only=True);headers=list(next(rows))
            checked=validate_rows(rows,headers,plan['expected_headers'],station['archive_name'],(plan['requested_start'],plan['requested_end']))
        finally:book.close()
        valid=Counter();missing=Counter();tokens=Counter()
        for row in checked:
            wc.writerow([code,row[1],proof['sha256']]+row[2:])
            for (parameter,unit),raw in zip(PARAMETERS,row[2:]):
                value=numeric_value(raw)
                if value is None:
                    missing[parameter]+=1
                    if raw is not None:tokens[str(raw)]+=1
                else:lc.writerow([code,row[1],parameter,value,unit,raw,proof['sha256']]);valid[parameter]+=1;counts[parameter]+=1
        dates=[r[1] for r in checked];days+=len(dates);receipts.append(proof)
        coverage.append({'station_id':code,'station_name':station['archive_name'],'zone_id':station['zone_id'],'actual_start':min(dates) if dates else None,'actual_end':max(dates) if dates else None,'station_days':len(dates),'valid_measurement_counts':dict(valid),'missing_or_non_numeric_counts':dict(missing),'non_numeric_source_tokens':dict(tokens),'source_sha256':proof['sha256'],'source_path':proof['local_path']})
    for name,content in [('daily-observations.csv',wide.getvalue()),('daily-measurements.csv',long.getvalue())]:immutable_write(out/name,content.encode('utf-8-sig'))
    for name,value in [('basin-meteo-stations.geojson',{'type':'FeatureCollection','features':plan['features']}),('station-request-plan.json',plan),('parameters.json',plan['parameters']),('download-receipts.json',{'downloads':receipts}),('station-coverage.json',coverage)]:immutable_json(out/name,value)
    artifacts={name:{'path':(out/name).relative_to(PROJECT).as_posix(),'sha256':digest(out/name)} for name in ['daily-observations.csv','daily-measurements.csv','basin-meteo-stations.geojson','station-request-plan.json','parameters.json','download-receipts.json','station-coverage.json']}
    result={'dataset':'Kazhydromet public meteorological database','source_url':plan['source_url'],'boundary_sha256':plan['boundary_sha256'],
        'requested_start':plan['requested_start'],'requested_end':plan['requested_end'],'frequency':'daily','stations':len(coverage),'station_days':days,'numeric_measurements':sum(counts.values()),'parameter_measurement_counts':dict(counts),'parameter_count':23,
        'actual_start':min((c['actual_start'] for c in coverage if c['actual_start']),default=None),'actual_end':max((c['actual_end'] for c in coverage if c['actual_end']),default=None),
        'sources':receipts,'artifacts':artifacts,'station_coverage':coverage,'reviewed_identity_proofs':plan['reviewed_proofs'],
        'limitations':['Requested reviewed Kazakhstan station subset only; not complete basin spatial coverage.','Missing/non-numeric source tokens retained in raw workbook and wide CSV, not zero-filled.','Daily series only, no historical climate statistics or normals mixed in.']}
    if plan.get('canonical_scope_manifest'):result.update(scope_id=plan['scope_id'],scope_manifest_sha256=plan['scope_manifest_sha256'],canonical_scope_manifest=plan['canonical_scope_manifest'])
    immutable_json(out/'manifest.json',result);return result


def import_and_verify(path,apply):
    from scripts.ingest_kazhydromet_climate import verified_input,ingest,observation_payload,document_id,reconcile_whitespace
    from backend.analytics.service import engine
    from sqlalchemy import MetaData,Table,select
    manifest,stations,documents,specs,rows=verified_input(path,PROJECT/read(path)['canonical_scope_manifest'] if read(path).get('canonical_scope_manifest') else None);db=engine()
    try:
        with db.connect() as c:
            tx=c.begin()
            try:
                result=ingest(c,stations,documents,specs,rows(),manifest['boundary_sha256'],refresh_whitespace_only=True)
                # Exact readback inside the same transaction before commit; includes existing overlap.
                md=MetaData();facts=Table('fact_observation',md,autoload_with=c);parameters=Table('dim_parameter',md,autoload_with=c);provenance=Table('fact_provenance',md,autoload_with=c)
                for key,spec in specs.items():spec['parameter_id']=c.execute(select(parameters.c.parameter_id).where(parameters.c.domain=='meteorology',parameters.c.parameter_name==key)).scalar_one()
                checked=0
                for row in rows():
                    expected=observation_payload(row,specs,manifest['boundary_sha256']);actual=c.execute(select(facts).where(facts.c.canonical_fact_id==expected['canonical_fact_id'])).mappings().one()
                    expected=reconcile_whitespace(expected,actual)
                    if any(actual[k]!=v for k,v in expected.items()):raise ValueError('Exact daily readback mismatch')
                    proof=c.execute(select(provenance).where(provenance.c.canonical_fact_id==expected['canonical_fact_id'],provenance.c.asset_id==document_id(row['source_sha256']))).mappings().all()
                    if len(proof)!=1 or proof[0]['metadata']['source_sha256']!=row['source_sha256']:raise ValueError('Exact source provenance missing')
                    checked+=1
                if checked!=manifest['numeric_measurements']:raise ValueError('Readback count mismatch')
                tx.commit() if apply else tx.rollback()
                return {**result,'exact_readback_rows':checked,'applied':apply}
            except Exception:tx.rollback();raise
    finally:db.dispose()


def verify_persisted(path):
    """Fresh SELECT-only exact facts, source documents and provenance readback."""
    from scripts.ingest_kazhydromet_climate import verified_input,observation_payload,document_id,SOURCE,URL,reconcile_whitespace
    from backend.analytics.service import engine
    from sqlalchemy import MetaData,Table,select,text
    manifest,stations,documents,specs,rows=verified_input(path,PROJECT/read(path)['canonical_scope_manifest'] if read(path).get('canonical_scope_manifest') else None);db=engine()
    try:
        with db.connect() as c:
            c.execute(text('SET TRANSACTION READ ONLY'))
            md=MetaData();tables={name:Table(name,md,autoload_with=c) for name in ['dim_parameter','dim_document','fact_observation','fact_provenance']}
            for key,spec in specs.items():
                t=tables['dim_parameter'];spec['parameter_id']=c.execute(select(t.c.parameter_id).where(t.c.domain=='meteorology',t.c.parameter_name==key)).scalar_one()
            for code,d in documents.items():
                expected=dict(asset_id=document_id(d['sha256']),source_id=SOURCE,original_filename=Path(d['local_path']).name,source_url=URL,
                    detected_format='xlsx',detected_mime_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',sha256=d['sha256'],bronze_path=d['local_path'],metadata={'station_code':code,'requested_inputs':d['requested_inputs']})
                t=tables['dim_document'];actual=c.execute(select(t).where(t.c.asset_id==expected['asset_id'])).mappings().one()
                if any(actual[k]!=v for k,v in expected.items()):raise ValueError('Fresh exact document mismatch')
            checked=0
            for row in rows():
                expected=observation_payload(row,specs,manifest['boundary_sha256']);t=tables['fact_observation']
                actual=c.execute(select(t).where(t.c.canonical_fact_id==expected['canonical_fact_id'])).mappings().one()
                expected=reconcile_whitespace(expected,actual)
                if any(actual[k]!=v for k,v in expected.items()) or actual['value_text'] is not None or actual['value_json'] is not None:raise ValueError('Fresh exact fact mismatch')
                code=row['station_id'];d=documents[code]
                proof=dict(canonical_fact_id=expected['canonical_fact_id'],asset_id=document_id(d['sha256']),source_id=SOURCE,evidence_id=f"xlsx:{code}:{row['date']}:{row['parameter_id']}",validation_score=None,
                    metadata={'source_sha256':d['sha256'],'source_path':d['local_path'],'source_column':specs[row['parameter_id']]['source_column'],'station_code':code,'date':row['date'],'source_value':row['raw_value']})
                t=tables['fact_provenance'];actual=c.execute(select(t).where(t.c.canonical_fact_id==proof['canonical_fact_id'],t.c.asset_id==proof['asset_id'],t.c.evidence_id==proof['evidence_id'])).mappings().one()
                if any(actual[k]!=v for k,v in proof.items()):raise ValueError('Fresh exact provenance mismatch')
                checked+=1
            if checked!=manifest['numeric_measurements']:raise ValueError('Fresh exact count mismatch')
            return {'status':'VERIFIED','read_only':True,'facts':checked,'provenance':checked,'documents':len(documents)}
    finally:db.dispose()


def run(root,start,end,station_codes,output,apply=False,allow_download=False,load_dwh=False,scope_manifest=None):
    if Path(root).resolve()!=PROJECT or ((allow_download or load_dwh) and not apply):raise ValueError('Explicit apply required; use project root')
    folder=Path(output).resolve()
    if folder==NAMESPACE or not folder.is_relative_to(NAMESPACE):raise ValueError('Use named version under climate-refresh-runs')
    if scope_manifest:
        groups=scope_station_groups(scope_manifest,station_codes)
        if len(groups)>1:
            results=[run(root,start,end,codes,folder/('canonical-'+codes[0]),apply,allow_download,load_dwh,scope_manifest) for codes in groups]
            return {'status':'SUCCEEDED' if apply else 'PLANNED','canonical_archive_groups':results,'stations':sum(len(g) for g in groups),'canonical_metadata_rebound':False}
    plan=prepare(start,end,station_codes,scope_manifest)
    from .full_run import RunLock
    with RunLock(PROJECT/'AI-For-Energy-parser/storage/orchestration/run-full.lock'):
        immutable_json(folder/'request-plan.json',plan)
        if not apply:return {'status':'PLANNED','stations':len(plan['stations']),'requested_start':start,'requested_end':end,'network_used':False,'output':str(folder)}
        receipt=folder/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]+'.json')
        try:
            if allow_download:subprocess.run(['node',str(PROJECT/'scripts/harvest_basin_climate_refresh.mjs'),str(folder)],cwd=PROJECT,check=True,timeout=600*len(plan['stations'])+120)
            normalized=normalize(folder,plan);path=folder/'normalized/manifest.json'
            trial=import_and_verify(path,False) if load_dwh else None
            imported=import_and_verify(path,True) if load_dwh else None
            verified=verify_persisted(path) if load_dwh else None
            result={'status':'SUCCEEDED','destination':'DWH' if load_dwh else 'LOCAL_VERSIONED_PUBLICATION_NOT_DWH','numeric_measurements':normalized['numeric_measurements'],'station_days':normalized['station_days'],'manifest_sha256':digest(path),'manifest_path':str(path),'trial':trial,'ingestion':imported,'persisted_verification':verified,'network_allowed':allow_download}
            immutable_json(receipt,result);return {**result,'receipt_path':str(receipt)}
        except Exception as exc:
            from .basin_profile import redact
            immutable_json(receipt,{'status':'FAILED','error_type':type(exc).__name__,'message':redact(str(exc))});raise
