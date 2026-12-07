"""Parameterized CHIRPS adapter using the existing kernel and basin run lifecycle."""
from __future__ import annotations
import argparse
import copy
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
import sys

PROJECT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / 'AI-For-Energy-parser'))
from src.orchestration.basin_profile import file_sha, run_profile
from scripts.ingest_basin_geoai_context import SOURCE_ID as CHIRPS_SOURCE_ID, source_descriptor
from scripts.basin_analysis_scope import load_analysis_scope

SCOPE = 'ili-balkhash-connected-v1'
ORIGINAL_ZONES_SHA256 = 'e951c887ff7b4aeeb053b375ef99f8b37e163ace375d55059979dd1a695745e1'
STORAGE = PROJECT / 'AI-For-Energy-parser/storage/orchestration/basin-refresh/chirps'


def validate_months(months, *, today=None):
    today = today or date.today()
    if not months or len(set(months)) != len(months):
        raise ValueError('Provide distinct nonempty calendar months')
    for month in months:
        if not re.fullmatch(r'\d{4}-\d{2}', month):
            raise ValueError('Months must use YYYY-MM')
        value = datetime.strptime(month, '%Y-%m').date()
        if value < date(1981,1,1) or value >= today.replace(day=1):
            raise ValueError('Only completed months from 1981 onward are supported; provider availability is checked separately')
    return sorted(months)


def write_immutable(path, payload):
    text = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    if path.exists():
        if json.loads(path.read_text(encoding='utf8')) != payload:
            raise ValueError('Versioned output conflict: ' + str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.partial')
    temporary.write_text(text, encoding='utf8'); temporary.replace(path)


def refresh_chirps(months, *, apply=False, allow_download=False, scope_id=SCOPE, load_dwh=False, scope_manifest=None):
    if load_dwh and not apply:
        raise ValueError('--load-dwh requires --apply')
    checked=load_analysis_scope(scope_manifest) if scope_manifest else None
    if checked and checked['scope_id']!=scope_id:raise ValueError('Requested scope differs from manifest')
    if scope_id != SCOPE and checked is None:
        raise ValueError('This adapter only supports the reviewed connected Ili-Balkhash scope')
    if allow_download and not apply:
        raise ValueError('--allow-download requires --apply')
    months = validate_months(months)
    files = {
        'geometry':'data/assessment_context/ili_balkhash_connected_basin.geojson',
        'zones':'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson',
        'base_publication':'data/assessment_context/ili_balkhash_precipitation.json',
        'kernel':'scripts/build_basin_precipitation.py',
        'mirror_adapter':'scripts/complete_basin_precipitation_history.py',
        'refresh_adapter':Path(__file__).relative_to(PROJECT).as_posix(),
        'scope_definition':'data/assessment_context/ili-balkhash-full-scope.json',
        'reference_definition':'data/assessment_context/ili-balkhash-full-reference.json',
        'context_loader':'scripts/ingest_chirps_basin_context.py',
        'immutable_loader':'scripts/ingest_basin_geoai_context.py',
    }
    if checked:
        files.update(geometry=checked['boundary_path'].relative_to(PROJECT).as_posix(),zones=checked['zones_path'].relative_to(PROJECT).as_posix(),
            scope_definition=checked['manifest_path'].relative_to(PROJECT).as_posix(),reference_definition=checked['manifest_path'].relative_to(PROJECT).as_posix(),
            base_publication='output/basin-coverage/balkhash-alakol-kz-20261118/chirps/publication.json',
            scope_adapter='scripts/build_scope_chirps.py',scope_helper='scripts/basin_analysis_scope.py')
        if scope_id!='balkhash-alakol-kz-v1':raise ValueError('No registered base publication for requested scope')
    else:
        scope = json.loads((PROJECT/files['scope_definition']).read_text(encoding='utf8'))
        reference = json.loads((PROJECT/files['reference_definition']).read_text(encoding='utf8'))
        if (file_sha(PROJECT/files['geometry']) != scope['boundary']['sha256']
            or reference['boundary_sha256'] != scope['boundary']['sha256']):
            raise ValueError('Requested boundary differs from reviewed scope')
        if file_sha(PROJECT/files['zones']) != ORIGINAL_ZONES_SHA256:
            raise ValueError('Requested zones differ from original reviewed analytical geometry')
        artifact = next(a for a in reference['artifacts'] if a['source_name']=='HydroBASINS' and a['level']==7)
        reference_path=(PROJECT/artifact['path']).resolve()
        if not reference_path.is_relative_to(PROJECT) or file_sha(reference_path)!=artifact['sha256']:
            raise ValueError('Reviewed zone reference proof changed')
        from shapely.geometry import shape
        a=json.loads((PROJECT/files['zones']).read_text(encoding='utf8'))['features']
        b=json.loads(reference_path.read_text(encoding='utf8'))['features']
        by_id=lambda rows:{str(f['properties']['HYBAS_ID']):shape(f['geometry']) for f in rows}
        actual,expected=by_id(a),by_id(b)
        if len(a)!=193 or len(actual)!=193 or set(actual)!=set(expected) or any(not actual[k].equals_exact(expected[k],0)for k in actual):
            raise ValueError('Requested zone identities/geometries differ from reviewed reference')
        files['reference_zones']=reference_path.relative_to(PROJECT).as_posix()
    inputs = {key:{'path':value,'sha256':file_sha(PROJECT/value)} for key,value in files.items()}
    request = {'source_id':'chirps_monthly','scope_id':scope_id,'months':months,'inputs':inputs,
               'destination':'IMMUTABLE_DWH_CONTEXT' if load_dwh else 'LOCAL_VERSIONED_PUBLICATION_NOT_DWH'}
    version = hashlib.sha256(json.dumps(request,sort_keys=True).encode()).hexdigest()[:20]
    folder = STORAGE/version
    request_path = folder/'request.json'; write_immutable(request_path, request)
    relative = lambda p:p.relative_to(PROJECT).as_posix()
    names = {'acquire':'acquisition.json','audit':'source-audit.json','normalize':'addition.json',
             'ingest':'merged-publication.json','verify':'verification.json'}
    stages = {}
    for index,name in enumerate(names):
        command = ['{python}',files['refresh_adapter'],'--request',relative(request_path),'--stage',name]
        if name == 'acquire' and allow_download:command.append('--allow-download')
        stage_inputs = [*inputs.values(), {'path':relative(request_path),'sha256':file_sha(request_path)}]
        if name != 'acquire':stage_inputs.append({'path':relative(folder/'acquisition.json')})
        if name in ('ingest','verify'):stage_inputs.append({'path':relative(folder/'addition.json')})
        if name == 'verify':stage_inputs.append({'path':relative(folder/'merged-publication.json')})
        stages[name] = {'availability':'command','cwd':'project','command':command,
            'script_sha256':inputs['refresh_adapter']['sha256'],'inputs':stage_inputs,
            'outputs':[{'path':relative(folder/names[name])}] + ([{'path':relative(folder/'dwh-context-payload.json')},{'path':relative(folder/'dwh-ingestion.json')}] if load_dwh and name=='ingest' else []),
            'depends_on':[list(names)[index-1]] if index else [],
            'mutates_dwh':load_dwh and name=='ingest','requires_network':(name=='acquire' and allow_download) or (load_dwh and name in ('ingest','verify')),
            'notes':'Versioned publication; existing documents/context are immutable; instrument facts untouched'}
    catalog = {'schema_version':1,'scope_id':scope_id,'pipelines':[{
        'id':'chirps-refresh-'+version,'source_id':'chirps_monthly','scope_id':scope_id,
        'period':{'months':months},'refresh_capability':'parameterized','stages':stages}]}
    # Authorization changes the command, not the scientific version directory.
    catalog_path=folder/('catalog-download.json' if allow_download else 'catalog-cached.json')
    write_immutable(catalog_path,catalog)
    result=run_profile(catalog_path,apply=apply)
    result['refresh_output_directory']=str(folder)
    result['destination']=request['destination']
    return result



def reuse_document_provenance(payload, documents):
    """Same pixel asset keeps its first publication provenance; science must agree."""
    result=copy.deepcopy(payload)
    for asset in result['assets']:
        old=documents.get(asset['asset_id'])
        if old is None:continue
        expected={'source_id':source_descriptor(payload.get('scope_id',SCOPE))['source_id'],'original_filename':Path(asset['path']).name,
                  'source_url':asset['source_url'],'detected_format':Path(asset['path']).suffix.lstrip('.'),
                  'sha256':asset['sha256'],'bronze_path':asset['path']}
        if any(old[k]!=v for k,v in expected.items()):raise ValueError('Existing CHIRPS document identity conflict')
        metadata=copy.deepcopy(old['metadata'])
        if metadata.pop('boundary_sha256',None)!=payload['boundary_sha256'] or metadata.pop('artifact_role',None)!='DERIVED_OR_CLIPPED_SPATIAL_ASSET':
            raise ValueError('Existing CHIRPS document scope conflict')
        ignore={'publication_path','publication_sha256'}
        if {k:v for k,v in metadata.items() if k not in ignore}!={k:v for k,v in asset['metadata'].items() if k not in ignore}:
            raise ValueError('Existing CHIRPS scientific metadata conflict')
        if not ignore.issubset(metadata):raise ValueError('Existing publication provenance missing')
        asset['metadata']=metadata
    return result


def execute_dwh_stage(folder, *, apply, scope_manifest=None):
    from sqlalchemy import text,bindparam
    from backend.analytics.service import engine
    from scripts import ingest_chirps_basin_context as loader
    payload,basin=loader.prepare(folder/'addition.json',scope_manifest=scope_manifest) if scope_manifest else loader.prepare(folder/'addition.json')
    db=engine()
    try:
        with db.connect() as c:
            if c.dialect.name=='postgresql':c.execute(text('SET TRANSACTION READ ONLY'))
            loader.check_duplicates(payload,c)
            ids=[a['asset_id'] for a in payload['assets']]
            documents={row['asset_id']:dict(row) for row in c.execute(text('SELECT * FROM dim_document WHERE asset_id IN :ids').bindparams(bindparam('ids',expanding=True)),{'ids':ids}).mappings()}
            before=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
        payload=reuse_document_provenance(payload,documents)
        for asset in payload['assets']:
            proof=(PROJECT/asset['metadata']['publication_path']).resolve()
            if not proof.is_relative_to(PROJECT) or file_sha(proof)!=asset['metadata']['publication_sha256']:
                raise ValueError('Original document publication proof changed')
        write_immutable(folder/'dwh-context-payload.json',payload)
        if apply:
            result=loader.ingest(payload,db,apply=True)
        verified=loader.readback(payload,db)
        with db.connect() as c:after=c.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
        if before!=after:raise ValueError('Instrument facts changed during context refresh')
        verification={'status':'PERSISTED_VERIFIED','payload_sha256':file_sha(folder/'dwh-context-payload.json'),
                      'addition_sha256':file_sha(folder/'addition.json'),**verified,
                      'instrument_observations_before':before,'instrument_observations_after':after,
                      'basin_aggregates_local_only':len(basin['observations'])}
        if apply:
            receipt=folder/'dwh-ingestion.json'
            if receipt.exists():
                previous=json.loads(receipt.read_text(encoding='utf8'))
                if previous['payload_sha256']!=verification['payload_sha256']:raise ValueError('Original ingestion receipt conflict')
                if result.get('inserted_context',0) or result.get('inserted_documents',0):raise ValueError('Replay unexpectedly inserted rows')
            else:write_immutable(receipt,{**result,**verification})
        return verification
    finally:db.dispose()


def execute_stage(request_path, name, allow_download=False):
    request_path=request_path.resolve()
    if not request_path.is_relative_to(STORAGE.resolve()):
        raise ValueError('Refresh request must live in versioned parser orchestration storage')
    request=json.loads(request_path.read_text(encoding='utf8'))
    months=validate_months(request['months'])
    scope_manifest=PROJECT/request['inputs']['scope_definition']['path'] if request['scope_id']!=SCOPE else None
    checked=load_analysis_scope(scope_manifest) if scope_manifest else None
    if checked and checked['scope_id']!=request['scope_id']:raise ValueError('Unreviewed scope')
    for item in request['inputs'].values():
        path=(PROJECT/item['path']).resolve()
        if not path.is_relative_to(PROJECT) or file_sha(path)!=item['sha256']:
            raise ValueError('Refresh input changed; prepare a new version')
    from scripts import complete_basin_precipitation_history as adapter
    kernel=adapter.kernel;folder=request_path.parent
    geometry=PROJECT/request['inputs']['geometry']['path']
    zones=PROJECT/request['inputs']['zones']['path']
    bounds=kernel.read_geometry(geometry).bounds
    read=lambda name:json.loads((folder/name).read_text(encoding='utf8'))
    base=json.loads((PROJECT/request['inputs']['base_publication']['path']).read_text(encoding='utf8'))
    def fetch(month,bounds,unused):
        if not checked:return adapter.fetch_mirror_window(month,bounds,allow_download=allow_download if name=='acquire' else False)
        from scripts.build_scope_chirps import scope_window
        originals={r['month']:r for r in base['sources']}
        original=originals.get(month)
        if original and original.get('requested_bounds')==list(bounds):
            adapter.verify_archives({'sources':[original],'observations':[]})
            return PROJECT/original['archive_path'],original
        cache=STORAGE/'scope-cache'/request['scope_id']/checked['boundary_sha256'][:20]
        return scope_window(month,bounds,cache,original=original,allow_download=allow_download if name=='acquire' else False)
    if name=='acquire':
        sources=[fetch(m,bounds,None)[1]for m in months]
        write_immutable(folder/'acquisition.json',{'months':months,'sources':sources})
    elif name=='audit':
        acquired=read('acquisition.json')
        if [s['month']for s in acquired['sources']]!=months:raise ValueError('Acquired month identities differ')
        adapter.verify_archives({'sources':acquired['sources'],'observations':[]})
        write_immutable(folder/'source-audit.json',{'status':'VERIFIED','months':months,
            'source_sha256':file_sha(folder/'acquisition.json'),'archive_count':len(months)*2})
    elif name=='normalize':
        addition=kernel.build(geometry,months,zones_path=zones,scope_manifest=scope_manifest,source_fetcher=fetch)
        adapter.validate_publication(addition);adapter.verify_archives(addition)
        if len(addition['zones'])!=(checked['zone_count']+1 if checked else 194):raise ValueError('Expected exact zones plus basin')
        write_immutable(folder/'addition.json',addition)
    elif name=='ingest':
        base=json.loads((PROJECT/request['inputs']['base_publication']['path']).read_text(encoding='utf8'))
        merged=adapter.merge_publications(base,read('addition.json'))
        write_immutable(folder/'merged-publication.json',merged)
        if request['destination']=='IMMUTABLE_DWH_CONTEXT':
            execute_dwh_stage(folder,apply=True,scope_manifest=scope_manifest)
    elif name=='verify':
        addition=read('addition.json');merged=read('merged-publication.json')
        adapter.validate_publication(addition);adapter.verify_archives(addition)
        base=json.loads((PROJECT/request['inputs']['base_publication']['path']).read_text(encoding='utf8'))
        if adapter.merge_publications(base,addition)!=merged:raise ValueError('Merge readback differs')
        expected_ids=set(checked['zone_ids'])|{checked['aggregate_id']} if checked else {str(f['properties']['HYBAS_ID'])for f in json.loads(zones.read_text(encoding='utf8'))['features']}|{'ili-balkhash-full-basin'}
        if checked:expected_ids=set(checked['zone_ids'])|{checked['aggregate_id']}
        if {z['zone_id']for z in addition['zones']}!=expected_ids or sorted(s['month']for s in addition['sources'])!=months:
            raise ValueError('Month/zone scope differs')
        dwh=execute_dwh_stage(folder,apply=False,scope_manifest=scope_manifest) if request['destination']=='IMMUTABLE_DWH_CONTEXT' else {}
        write_immutable(folder/'verification.json',{'status':'VERIFIED','months':months,'zones':len(expected_ids),
            'new_version_observation_rows':len(addition['observations']),
            'merged_months':len(merged['sources']),'merged_rows':len(merged['observations']),
            'existing_rows_preserved':len(base['observations']),'active_publication_changed':False,
            'dwh_modified':False,'dwh_readback':dwh,'addition_sha256':file_sha(folder/'addition.json'),
            'merged_publication_sha256':file_sha(folder/'merged-publication.json')})
    else:raise ValueError('Unknown stage')
    print(json.dumps({'status':'SUCCEEDED','stage':name,'months':months,'destination':request['destination']}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--stage',choices=['acquire','audit','normalize','ingest','verify'],required=True)
    parser.add_argument('--allow-download',action='store_true')
    args=parser.parse_args()
    if args.allow_download and args.stage!='acquire':parser.error('Download authorization only belongs to acquisition')
    execute_stage(args.request,args.stage,args.allow_download)
