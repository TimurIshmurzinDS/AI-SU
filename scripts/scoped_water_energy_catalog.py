"""Kazakhstan water-energy execution profile over existing parser adapters."""
import json,hashlib
from pathlib import Path
from datetime import datetime,timezone
from scripts.basin_analysis_scope import load_analysis_scope,ROOT

BASE='output/basin-coverage/balkhash-alakol-kz-20261118/'
SCOPE='balkhash-alakol-kz-v1'
FAMILIES={
 'chirps':('basin-refresh','--months YYYY-MM --scope '+SCOPE),
 'hydro':('basin-hydro-refresh','--start YYYY-MM-DD --end YYYY-MM-DD --station-code CODE --output AI-For-Energy-parser/storage/orchestration/hydro-refresh-runs/VERSION'),
 'climate':('basin-climate-refresh','--start YYYY-MM-DD --end YYYY-MM-DD --station-code CODE --output AI-For-Energy-parser/storage/orchestration/climate-refresh-runs/VERSION'),
 'jrc':('basin-jrc-refresh','--months YYYY-MM'),
 'gdo':('basin-gdo-refresh','--year YYYY --output AI-For-Energy-parser/storage/orchestration/gdo-refresh-runs/VERSION'),
 'gfm':('basin-gfm-refresh','--month YYYY-MM'),
 'modis_et':('basin-modis-refresh','--dataset et --year YYYY --output AI-For-Energy-parser/storage/orchestration/modis-refresh-runs/VERSION'),
 'modis_snow':('basin-modis-refresh','--dataset snow --year YYYY --output AI-For-Energy-parser/storage/orchestration/modis-refresh-runs/VERSION'),
 'esri':('basin-esri-refresh','--year YYYY'),
 'hls':('basin-water-index-refresh','--dataset hls --start YYYY-MM-DD --end YYYY-MM-DD --output AI-For-Energy-parser/storage/orchestration/water-index-refresh-runs/VERSION'),
 'landsat':('basin-water-index-refresh','--dataset landsat --start YYYY-MM-DD --end YYYY-MM-DD --output AI-For-Energy-parser/storage/orchestration/water-index-refresh-runs/VERSION')}

def sha(p):
    with Path(p).open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def pipeline_id(family):
    if family not in FAMILIES:raise ValueError('Unsupported pipeline family')
    return SCOPE+'.'+family
def checked_path(p,*,root=ROOT):
    path=(root/p).resolve()
    if not path.is_relative_to(root.resolve()):raise ValueError('Catalog path outside workspace')
    return path
def proof(p):
    path=checked_path(p)
    return {'path':path.relative_to(ROOT).as_posix(),'sha256':sha(path)}
def refresh_contract(family,scope):
    if family not in FAMILIES:raise ValueError('Unsupported water-energy family')
    command,args=FAMILIES[family]
    return {'entrypoint':'python -m src.cli','cwd':'project; PYTHONPATH=AI-For-Energy-parser','command':command,
        'arguments_template':args+' --scope-manifest '+scope,'default':'plan only',
        'apply_flags':'--apply --allow-download'+('' if family=='hydro'else ' --load-dwh'),
        'follow_up':('basin-hydro-ingest --run-folder SAME --apply')if family=='hydro'else None,
        'network_requires_explicit_opt_in':True,'active_publication_overwrite':False,
        'limitations':'Provider availability, bounded periods and QA apply. A tested cached replay does not certify a future provider release.'}

def build(scope_manifest,output):
    scope=load_analysis_scope(scope_manifest)
    if scope['scope_id']!=SCOPE:raise ValueError('This profile requires Kazakhstan Balkhash-Alakol')
    scope_path=scope['manifest_path'].relative_to(ROOT).as_posix();target=checked_path(output)
    if target==ROOT/'data/assessment_context/water_energy_pipeline_catalog.json':raise ValueError('Cannot overwrite legacy scope catalog')
    folder=ROOT/BASE
    payloads={
      'chirps':['chirps/dwh-context-payload.json'],
      'gdo':['gdo-spi1-2024/dwh-context-payload.json'],
      'gfm':['gfm-june2024/dwh-context-payload.json'],
      'modis_et':['modis-context/dwh-context-payload.json'],'modis_snow':['modis-context/dwh-context-payload.json'],
      'esri':[f'context/esri-{y}/payload.json'for y in range(2017,2024)],
      'hls':['context/hls/payload.json','hls-gapfill/dwh-context-payload.json'],
      'landsat':['context/landsat/payload.json']}
    docs={'chirps':['chirps/publication.json','chirps/dwh-readback-verification.json'],
      'hydro':['hydro/ingestion.json','hydro/verification.json'],
      'climate':['kazhydromet-climate-additions/manifest.json','kazhydromet-climate-additions/scope-membership-payload.json','kazhydromet-climate-additions/dwh-exact-readback.json'],
      'jrc':['jrc/manifest.json','jrc/verification.json'],
      'gdo':['gdo-spi1-2024/manifest.json'],'gfm':['gfm-june2024/manifest.json'],
      'modis_et':['modis-annual-et/manifest.json'],'modis_snow':['modis-snow-2024/manifest.json'],
      'esri':[f'esri/esri-{y}/manifest.json'for y in range(2017,2024)],
      'hls':['water-indices/hls/manifest.json','hls-gapfill/manifest.json'],
      'landsat':['water-indices/landsat/manifest.json']}
    rows=[]
    # Imported validators are part of the executable contract, not merely the CLI file.
    adapter_inputs=[proof('scripts/'+name+'.py')for name in (
        'basin_analysis_scope','scoped_water_energy_catalog','ingest_basin_geoai_context',
        'ingest_scope_static_context','ingest_balkhash_alakol_hydro',
        'verify_climate_scope_additions','build_balkhash_alakol_jrc')]
    for family in FAMILIES:
        paths=list(dict.fromkeys(payloads.get(family,[])+docs[family]))
        for value in payloads.get(family,[]):
            directory=Path(value).parent
            receipt=directory/('ingestion.json'if Path(value).name=='payload.json'else 'dwh-context-ingestion.json')
            paths.append(receipt.as_posix())
        missing=[BASE+p for p in paths if not(folder/p).is_file()]
        artifacts=[proof(BASE+p)for p in paths if(folder/p).is_file()]
        stages={}
        for phase in ('acquire','audit','normalize','ingest','verify'):
            command=['{python}','scripts/verify_scoped_basin_pipeline.py','--catalog',target.relative_to(ROOT).as_posix(),'--pipeline',family]
            if phase in ('ingest','verify'):command.append('--live')
            stages[phase]={'availability':'blocked' if missing else 'command','command':None if missing else command,
                'cwd':'project','script_sha256':sha(ROOT/'scripts/verify_scoped_basin_pipeline.py'),
                'inputs':[proof(scope_path),*adapter_inputs,*artifacts],'outputs':artifacts if phase in ('acquire','normalize','ingest')else [],
                'mutates_dwh':False,'requires_network':phase in ('ingest','verify'),'preserve_paths':[],
                'depends_on':[] if phase=='acquire'else ['acquire'] if phase=='audit'else ['audit'] if phase=='normalize'else ['normalize'] if phase=='ingest'else ['ingest'],
                'cache_policy':'always_run' if phase in ('audit','verify')else 'skip_only_if_all_declared_outputs_match_sha256',
                'notes':'Historical verified snapshot adoption/readback only; new acquisition and clean/load use the separate versioned refresh command.'}
        rows.append({'id':pipeline_id(family),'source_id':family,'scope_id':SCOPE,'period':{'semantics':'Exact bounded source periods are retained in pinned manifests'},
            'status':'PENDING_ARTIFACTS'if missing else 'SNAPSHOT_AVAILABLE_PENDING_LIVE_RUN','missing':missing,
            'artifacts':artifacts,'context_payloads':[BASE+p for p in payloads.get(family,[])],
            'refresh_capability':'fixed_snapshot','new_period_refresh':refresh_contract(family,scope_path),'stages':stages})
    static=[]
    for p in [folder/'manifest-v2.json',folder/'geometry-verification-v2.json',folder/'dwh-scope/payload-v2.json',folder/'osm/manifest.json',
              folder/'osm/dwh/ingestion.json',folder/'osm/dwh/verification.json',folder/'osm/dwh/source-geometry-verification.json',
              *sorted((folder/'context').glob('*/ingestion.json')),*sorted((folder/'ontology').glob('*/manifest.json'))]:
        if p.is_file():static.append(proof(p))
    result={'schema_version':1,'scope_id':SCOPE,'boundary_sha256':scope['boundary_sha256'],'zone_count':scope['zone_count'],
        'captured_at':datetime.now(timezone.utc).isoformat(),'status':'BOUNDED_SNAPSHOT_NOT_FULL_HISTORY_CERTIFICATE',
        'stage_order':['acquire','audit','normalize','ingest','verify'],'scope_manifest':proof(scope_path),
        'pipelines':rows,'static_and_reference_evidence':static,
        'exclusions':['China assets and geometry','POI/buildings','unrelated training datasets'],
        'limitations':['Research-derived management polygon intersected with cartographic Kazakhstan; not a certified legal vector.',
            'Catalog availability is not live DWH verification. Run basin-run --apply for current audit/readback.',
            'Historical snapshot reuse is explicit; use eleven versioned refresh commands for new periods.',
            'No claim of complete historical/provider archives or valid remote-sensing coverage in every zone.']}
    target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return {'path':target.relative_to(ROOT).as_posix(),'sha256':sha(target),'pipelines':len(rows),'pending':[r['id']for r in rows if r['missing']]}
