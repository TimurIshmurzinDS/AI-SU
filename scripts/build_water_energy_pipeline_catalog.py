"""Inventory existing bounded pipelines; does not acquire or ingest data."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
BASE='output/basin-coverage/geoai-20261117/'
CONT='output/basin-coverage/continuation-20261118/'
TARGET=ROOT/'data/assessment_context/water_energy_pipeline_catalog.json'

# These are separate versioned refresh commands. Historical stage commands below
# retain their original bounds and must never silently become current-period jobs.
REFRESH_COMMANDS={
    'chirps_monthly':('basin-refresh','--months YYYY-MM --apply --allow-download --load-dwh','Completed months from 1981; source availability checked'),
    'kazhydromet_hydro_history':('basin-hydro-refresh','--start YYYY-MM-DD --end YYYY-MM-DD --station-code CODE --output storage/orchestration/hydro-refresh-runs/VERSION --apply --allow-download','Reviewed 66 station identities; up to 366 days; then basin-hydro-ingest --run-folder SAME --apply'),
    'kazhydromet_daily_climate':('basin-climate-refresh','--start YYYY-MM-DD --end YYYY-MM-DD --station-code CODE --output storage/orchestration/climate-refresh-runs/VERSION --apply --allow-download --load-dwh','Reviewed 38 stations; up to 366 days; daily series only'),
    'jrc_monthly_water':('basin-jrc-refresh','--months YYYY-MM --apply --allow-download --load-dwh','JRC v1.5 months 2022–2024; zone matrix, not automatic waterbody history extension'),
    'gdo_continuation':('basin-gdo-refresh','--year YYYY --output storage/orchestration/gdo-refresh-runs/VERSION --apply --allow-download --load-dwh','Completed year; 36 SPI-1 dekads; provider archive availability checked'),
    'gfm_continuation':('basin-gfm-refresh','--month YYYY-MM --apply --allow-download --load-dwh','Completed month; full intersecting STAC acquisitions and strict QA'),
    'modis_et':('basin-modis-refresh','--dataset et --year YYYY --output storage/orchestration/modis-refresh-runs/VERSION --apply --allow-download --load-dwh','Completed year since 2000; source actual period controls annual/partial-year units'),
    'modis_snow':('basin-modis-refresh','--dataset snow --year YYYY --output storage/orchestration/modis-refresh-runs/VERSION --apply --allow-download --load-dwh','Completed year since 2000; requires complete 46-period cycle'),
    'esri':('basin-esri-refresh','--year YYYY --apply --allow-download --load-dwh','Completed year since 2017; provider release availability checked'),
    'hls_baseline':('basin-water-index-refresh','--dataset hls --start YYYY-MM-DD --end YYYY-MM-DD --output storage/orchestration/water-index-refresh-runs/VERSION --apply --allow-download --load-dwh','Bounded window and explicit scene cap; mixed-date valid-pixel composite, not every available pixel'),
    'landsat_baseline':('basin-water-index-refresh','--dataset landsat --start YYYY-MM-DD --end YYYY-MM-DD --output storage/orchestration/water-index-refresh-runs/VERSION --apply --allow-download --load-dwh','Bounded window and explicit scene cap; original QA retained'),
}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def proof(path,role='manifest'):
    p=ROOT/path
    return {'path':path,'sha256':sha(p),'role':role} if p.is_file() else {'path':path,'role':role,'missing':True}


def stage(script=None,args=(),outputs=(),*,availability=None,notes='',dwh=False,network=False):
    if script:
        p=ROOT/'scripts'/script
        if not p.is_file():raise ValueError(script)
        return {'availability':'command','command':['node' if script.endswith('.mjs') else '{python}','scripts/'+script,*args],
                'script_sha256':sha(p),'cwd':'project','outputs':[proof(p) for p in outputs],
                'mutates_dwh':dwh,'requires_network':network,'writes_existing_outputs':True,
                'notes':notes,'cache_policy':'skip_only_if_all_declared_outputs_match_sha256'}
    return {'availability':availability or 'not_applicable','command':None,'cwd':'project','outputs':[proof(p) for p in outputs],
            'mutates_dwh':False,'requires_network':False,'notes':notes}


def pipeline(identifier,source,period,manifest,acquire=None,normalize=None,ingest=None,verify=None,audit=None,registry=None,notes=''):
    return {'id':identifier,'source_id':source,'parser_registry_source_id':registry,
            'scope_id':'ili-balkhash-connected-v1','spatial_scope':'Reviewed full transboundary basin;193L7 zones. Stations remain point observations.',
            'period':period,'status':'EXISTING_VERIFIED_ARTIFACTS' if manifest and (ROOT/manifest).is_file() else 'REFERENCED_EXISTING_WORKFLOW',
            'auth':'anonymous_public_sources; local DWH credentials required only for DWH stages',
            'artifacts':[proof(manifest)] if manifest else [],'notes':notes,
            'stages':{'acquire':acquire or stage(),'audit':audit or stage(),'normalize':normalize or stage(),
                      'ingest':ingest or stage(availability='manual',notes='No dedicated bounded ingestion CLI mapped.'),'verify':verify or stage(availability='manual',notes='No dedicated executable verifier mapped; use pinned receipts and source checksums.')}}


def main():
    rows=[]
    def add(*a,**kw):rows.append(pipeline(*a,**kw))
    hydro=BASE+'kazhydromet-hydro/';climate=BASE+'kazhydromet-climate/'
    historical_registry=hydro+'historical-registry-f2c4bc955bc067be0dd8b71535dd2e15578953a84f4ad37189943c3702bf02d1.jsonl'
    add('kazhydromet_hydro_history','kazhydromet',{'start':'1994-01-01','end':'2024-12-31'},hydro+'manifest.json',registry='kazhydromet',
        acquire=stage('acquire_kazhydromet_hydro_history.py',['--acquire'],[hydro+'manifest.json'],network=True,notes='Uses existing table_3-probe.json registry; acquisition also normalizes.'),
        normalize=stage('acquire_kazhydromet_hydro_history.py',outputs=[hydro+'manifest.json']),
        ingest=stage('ingest_kazhydromet_hydro_archive.py',['--apply','--historical-registry',historical_registry],[hydro+'dwh-ingestion.json'],dwh=True),
        verify=stage('verify_kazhydromet_hydro_archive.py',['--historical-registry',historical_registry],notes='Exact persisted fact/provenance SELECT-only verification; relocated historical registry bytes match original manifest SHA.'))
    cm=json.loads((ROOT/climate/'manifest.json').read_text(encoding='utf8'))
    add('kazhydromet_daily_climate','kazhydromet',{'start':cm['actual_start'],'end':cm['actual_end'],'semantics':'actual station-variable dates vary'},climate+'manifest.json',registry='kazhydromet',
        acquire=stage('harvest_basin_climate.mjs',outputs=[climate+'download-receipts.json'],network=True,notes='Requires reviewed station-request-plan.json, frontend Playwright and installed Edge; build_basin_climate.py --prepare creates request plan.'),
        normalize=stage('build_basin_climate.py',outputs=[climate+'manifest.json']),
        ingest=stage('ingest_kazhydromet_climate.py',['--apply'],[climate+'dwh-ingestion.json'],dwh=True),
        verify=stage('verify_kazhydromet_climate_dwh.py',notes='Also verifies historical reference statistics; requires both imports.'))
    add('kazhydromet_historical_climate_statistics','kazhydromet',{'start':None,'end':'2020-12-31','semantics':'station opening through2020; not standard30year normals'},climate+'normals-manifest.json',registry='kazhydromet',
        acquire=stage('harvest_basin_climate_normals.mjs',outputs=[climate+'normals-download-receipts.json'],network=True),
        normalize=stage('build_basin_climate_normals.py',outputs=[climate+'normals-manifest.json']),
        ingest=stage('ingest_kazhydromet_climate_normals.py',['--apply'],[climate+'normals-dwh-ingestion.json'],dwh=True),
        verify=stage('verify_kazhydromet_climate_dwh.py',notes='Requires both daily and historical-statistics imports; NULL observation dates preserved.'))
    chirps=json.loads((ROOT/'data/assessment_context/ili_balkhash_precipitation.json').read_text(encoding='utf8'))
    chirps_months=sorted({s['month'] for s in chirps['sources']})
    add('chirps_monthly','chirps',{'start_month':chirps_months[0],'end_month':chirps_months[-1],'available_months':chirps_months},'data/assessment_context/ili_balkhash_precipitation.json',
        acquire=stage('complete_basin_precipitation_history.py',['--acquire','--allow-download'],['data/assessment_context/ili_balkhash_precipitation_2023_2024_20261117.json'],network=True,notes='Only missing2023–2024addition; earlier2019–2022baseline remains prerequisite.'),
        normalize=stage('complete_basin_precipitation_history.py',['--apply'],['data/assessment_context/ili_balkhash_precipitation.json'],notes='Applies local publication merge, not DWH.'),
        audit=stage('ingest_chirps_basin_context.py',notes='Full source SHA validation and immutable DWH dry-run; no observations inserted.'),
        ingest=stage('ingest_chirps_basin_context.py',['--apply'],[CONT+'chirps-context/dwh-context-payload.json',CONT+'chirps-context/dwh-context-ingestion.json'],dwh=True),
        verify=stage('ingest_chirps_basin_context.py',['--verify-only'],notes='Exact persisted context and document readback; all temporal rows hidden from generic map.'),notes='CHIRPS gridded estimate, not gauge measurements; basin aggregate remains separate local publication.')
    for kind,period in [('et',{'start':'2000-02-18','end':'2025-12-31','semantics':'2000partial year'}),('snow',{'start':'2024-01-01','end':'2024-12-31','semantics':'46eight-day maximum-extent composites'})]:
        folder=BASE+('modis-annual-et/' if kind=='et' else 'modis-snow-2024/')
        add('modis_'+kind,'modis',period,folder+'manifest.json',
            acquire=stage('build_basin_modis_'+kind+'.py',outputs=[folder+'manifest.json'],network=True,notes='Combined acquisition and normalization; hardcoded agreed period.'),
            normalize=stage(notes='Combined with acquire; no separate normalization CLI.'),
            ingest=stage(availability='manual',notes='Handled once by water_energy_context_bundle; do not repeat shared83asset import per source.'),
            verify=stage('verify_basin_modis.py',[kind]),audit=stage('audit_basin_modis_nulls.py',notes='Read-only source audit writes new requirement-gap-audit evidence.'))
    for dataset,period in [('esri',{'start':'2017-01-01','end':'2023-12-31'}),('nasadem',{'start':'2000-02-11','end':'2000-02-22'})]:
        folder=BASE+'additional-rasters/'+('esri-2023/' if dataset=='esri' else 'nasadem/')
        outputs=[BASE+'additional-rasters/esri-'+str(y)+'/manifest.json' for y in range(2017,2024)] if dataset=='esri' else [folder+'manifest.json']
        add(dataset,dataset,period,folder+'manifest.json',acquire=stage('build_basin_additional_rasters.py',['--dataset',dataset],outputs,network=True),
            ingest=stage(availability='manual',notes='Handled by shared water_energy_context_bundle.'),notes='Landcover is runoff context; NASADEM is elevation, not current water surface.')
    for dataset in ['hls','landsat']:
        folder=BASE+'water-indices/'+dataset+'/'
        add(dataset+'_baseline',dataset,{'start':'2024-06-01','end':'2024-09-30'},folder+'manifest.json',
            acquire=stage('build_basin_water_indices.py',['--dataset',dataset],[folder+'manifest.json'],network=True),
            ingest=stage(availability='manual',notes='Handled by shared water_energy_context_bundle.'),
            verify=stage('verify_basin_water_indices.py',['--dataset',dataset]))
    add('water_energy_context_bundle','derived_water_energy',{'start':'2000-02-18','end':'2025-12-31','semantics':'83datasets/period assets; each row has its own period'},BASE+'water-energy/dwh-context-payload.json',
        normalize=stage('ingest_water_energy_context.py',outputs=[BASE+'water-energy/dwh-context-payload.json'],notes='Prepares payload; also writes ingestion receipt. Requires all Esri/NASADEM/MODIS/HLS/Landsat manifests.'),
        ingest=stage('ingest_water_energy_context.py',['--apply'],[BASE+'water-energy/dwh-context-ingestion.json'],dwh=True),
        verify=stage('verify_water_energy_dwh.py'))
    for product,folder in [('hls','hls-gapfill/'),('gfm','water-sources/gfm-june2024/'),('gdo','water-sources/gdo-spi1-2024/')]:
        folder=CONT+folder
        if product=='hls':
            acq=stage(availability='manual',outputs=[folder+'manifest.json'],notes='Final324scene archive immutable. build_hls_gapfill.py accepts --max-scenes,--extra-candidates,--resume, but no unattended replay command without reviewed candidate plan.')
            norm=stage(notes='Final gapfill derived during reviewed acquisition.')
            verify=stage('verify_water_energy_dwh.py',['--folder',folder])
        elif product=='gfm':
            acq=stage('acquire_gfm_basin_month.py',outputs=[folder+'source-ledger.json'],network=True,notes='Requires existing gfm-june2024-selected.json; standalone catalog-selection CLI missing.')
            norm=stage('build_gfm_basin_context.py',outputs=[folder+'manifest.json'])
            verify=stage('verify_water_energy_dwh.py',['--folder',folder])
        else:
            acq=stage(availability='manual',outputs=[CONT+'water-sources/gdo-archive-provenance.json'],notes='Anonymous2024archive acquired; no standalone existing download CLI found.')
            norm=stage('build_gdo_spi_basin.py',outputs=[folder+'manifest.json'])
            verify=stage('verify_water_energy_dwh.py',['--folder',folder])
        add(product+'_continuation',product,{'start':'2024-01-01' if product=='gdo' else '2024-06-01','end':'2024-12-31' if product=='gdo' else ('2024-09-30' if product=='hls' else '2024-06-30')},folder+'manifest.json',acquire=acq,normalize=norm,
            ingest=stage('ingest_basin_continuation.py',[product,'--apply'],[folder+'dwh-context-ingestion.json'],dwh=True),verify=verify,
            audit=stage('verify_hls_gapfill.py') if product=='hls' else stage('verify_gfm_context.py') if product=='gfm' else None)
    china=CONT+'china-hydropower/'
    add('china_hpp','global_hydropower_tracker',{'semantics':'existing dated GEM snapshot plus reviewed public identity evidence; not current operating census'},china+'manifest.json',registry='global_hydropower_tracker',
        acquire=stage(availability='manual',outputs=[china+'snapshot-origin-manifest.json'],notes='Existing manually obtained GEM snapshot; new provider download requires contact/license workflow. Public document acquisition alone does not replace snapshot.'),
        audit=stage('review_china_hydropower_evidence.py',notes='Requires already acquired primary-source-manifest.json.'),
        normalize=stage('stage_china_hydropower.py',outputs=[china+'manifest.json']),
        ingest=stage('ingest_china_hydropower.py',['--apply'],[china+'integration.json'],dwh=True),
        verify=stage('verify_china_hydropower.py',notes='Read-only exact DWH identities/facilities/membership and required GraphDB triples.'),
        notes='Energy-facility and ontology publication have separate existing receipts; this CLI alone is not full graph publication.')
    add('scope_geometry','hydrobasins',{'semantics':'reviewed static193L7 scope'},'data/assessment_context/ili-balkhash-full-scope.json',registry='hydrobasins',
        acquire=stage(availability='manual',outputs=['data/assessment_context/ili-balkhash-full-reference.json'],notes='Use reviewed HydroBASINS reference archives; do not replace with national-clipped parser registry geometry.'),
        audit=stage('audit_basin_geometry_serialization.py'),normalize=stage('repair_basin_geometry.py',outputs=[CONT+'geometry-repair-v1/manifest.json'],notes='Separate geometry revision only; never silently replaces immutable reviewed boundary.'),
        ingest=stage('complete_full_basin_reference.py',['--apply'],['data/assessment_context/ili-balkhash-full-reference.json'],dwh=True),verify=stage(availability='manual',notes='Legacy verify_full_basin.py hardcodes26HPP/3China and November5receipt; incompatible with current27canonicalHPP. Do not execute as current acceptance.'))
    add('connected_membership','reviewed_basin_membership',{'semantics':'versioned canonical point-to-basin relationship'},CONT+'connected-membership/membership-payload.json',
        ingest=stage('ingest_connected_basin_membership.py',['--apply'],[CONT+'connected-membership/ingestion.json',CONT+'connected-membership/membership-payload.json'],dwh=True),verify=stage('verify_connected_basin_membership.py'))
    add('osm_water_energy','osm',{'semantics':'retrieval snapshot; incomplete voluntary inventory'},BASE+'osm/manifest.json',registry='osm_eo_hydro',
        acquire=stage('build_basin_osm_context.py',outputs=[BASE+'osm/manifest.json'],network=True),notes='Water/energy geometries; no unrestricted POI acquisition.')
    for kind,source,period in [('dem','copernicus_dem',{'semantics':'Static Copernicus GLO90 elevation model, not contemporary water level'}),('landcover','worldcover',{'start':'2021-01-01','end':'2021-12-31'})]:
        manifest='output/geoai-baseline/'+kind+'-manifest.json'
        add(kind+'_baseline',source,period,manifest,
            acquire=stage('build_basin_geoai_rasters.py',['--dataset',kind],[manifest],network=True),
            ingest=stage(availability='manual',outputs=[BASE+'geoai-dwh-ingestion.json'],notes='Already included in baseline GeoAI bundle; generic bundle also contains excluded general-context sources and should not be blindly replayed for water-only refresh.'))
    add('sentinel2_visual','sentinel2',{'start':'2024-06-01','end':'2024-09-30'},'output/geoai-baseline/sentinel2-rgb-manifest.json',
        acquire=stage('build_basin_geoai_rgb.py',outputs=['output/geoai-baseline/sentinel2-rgb-manifest.json'],network=True,notes='Requires pinned complete STAC catalog and DEM grid; RGB overview context only.'),
        ingest=stage(availability='not_applicable',notes='Visual raster publication; no physical water observation implied.'))
    jrc='data/assessment_context/ili_balkhash_jrc_manifest.json'
    jrc_data=json.loads((ROOT/jrc).read_text(encoding='utf8'))
    add('jrc_monthly_water','jrc',{'available_months':jrc_data['requested_months']},jrc,
        acquire=stage(availability='manual',outputs=[jrc],notes='Existing ingest_basin_jrc.py combines download/normalization and optional DWH; do not duplicate acquisition as independent stages.'),
        ingest=stage(availability='manual',notes='Existing immutable snapshot already imported; no standalone safe automatic refresh importer mapped. Dedicated verification checks actual persisted full snapshot.'),
        verify=stage('verify_basin_jrc.py',notes='SELECT-only exact persisted zone/waterbody month rows and original source hashes. Does not rerun combined acquisition/import.'))
    native=CONT+'requirement-gap-audit/optical-native/'
    add('native_optical_supplement','landsat',{'start':'2024-09-03','end':'2024-09-03'},native+'manifest.json',
        audit=stage('ingest_native_optical_supplement.py',notes='Independent native hashes/QA/scalarweights and DWH dry-run; does not rebuild audit manifest.'),
        normalize=stage('prepare_native_optical_context_proposal.py',outputs=[native+'context-proposal.json']),
        ingest=stage('ingest_native_optical_supplement.py',['--apply'],[native+'supplement-ingestion.json',native+'context-proposal.json'],dwh=True),verify=stage('ingest_native_optical_supplement.py',['--verify-only']),
        notes='Only one zone,8pixels0.02921%;2supplementary metrics never replace coarse-grid NULL.')
    gfm_native=CONT+'gfm-missingness-audit/'
    add('native_gfm_supplement','gfm',{'start':'2024-06-18','end':'2024-06-18'},gfm_native+'context-proposal.json',
        acquire=stage(availability='manual',outputs=[gfm_native+'context-proposal.json',gfm_native+'native-supplement-proposal.json'],notes='Existing five-band native archive; no network or original-grid rebuild.'),
        audit=stage('ingest_gfm_native_supplement.py',notes='Independent paired native QA/grid/area verification and immutable DWH dry-run.'),
        ingest=stage('ingest_gfm_native_supplement.py',['--apply'],[gfm_native+'context-proposal.json',gfm_native+'supplement-ingestion.json'],dwh=True),
        verify=stage('ingest_gfm_native_supplement.py',['--verify-only']),
        notes='24 native pixels in one zone,0.02675% area; observed zero only on that valid single-acquisition sample. Original monthly NULL remains.')
    ledger_path=CONT+'source-execution.json';ledger=json.loads((ROOT/ledger_path).read_text(encoding='utf8'))
    blocked=[{'source_id':r['id'],'status':r['execution_status'],'reason':r.get('reason'),'official_source':r.get('official_source')} for r in ledger['sources'] if any(t in r['execution_status'] for t in ['OUTSIDE','EXCLUDED','ACCESS_REQUIRED','NO_INTERSECTION'])]
    blocked.extend([{'source_id':'glofas','status':'blocked','reason':'EWDS account/token and dataset-license acceptance required; no automated account creation.'},
                    {'source_id':'dahiti','status':'blocked','reason':'Public target metadata; time-series downloads require authenticated access.'},
                    {'source_id':'hydroweb','status':'blocked','reason':'CNES client requires personal API key.'},
                    {'source_id':'cdr2','status':'no_intersections','reason':'Public archive actually downloaded;1196catalog/310reconstructed gauges have zero exact basin intersections.'},
                    {'source_id':'hydrosat','status':'access_unverified','reason':'Official endpoint TLS failure in this environment; not evidence of dataset absence.'}])
    # Cache proofs include declared native sources, not just a manifest file. No archive is downloaded or rehashed here.
    for row in rows:
        for phase,st in row['stages'].items():
            if phase not in ('acquire','normalize'):continue
            extra=[]
            for output in list(st['outputs']):
                p=ROOT/output['path']
                if not p.is_file() or p.suffix!='.json':continue
                data=json.loads(p.read_text(encoding='utf8'))
                def walk(obj):
                    if isinstance(obj,dict):
                        path=obj.get('path') or obj.get('local_path');digest=obj.get('sha256')
                        if isinstance(path,str) and isinstance(digest,str) and len(digest)==64:
                            pp=Path(path);pp=pp if pp.is_absolute() else ROOT/pp
                            if pp.resolve().is_relative_to(ROOT.resolve()):extra.append({'path':pp.resolve().relative_to(ROOT.resolve()).as_posix(),'sha256':digest,'role':'referenced_source_or_artifact'})
                        for v in obj.values():walk(v)
                    elif isinstance(obj,list):
                        for v in obj:walk(v)
                walk(data)
            st['outputs']=list({p['path']:p for p in st['outputs']+extra}.values())
            if row['id']=='kazhydromet_hydro_history':
                for item in st['outputs']:
                    if item['path']=='AI-For-Energy-parser/storage/canonical/entities.jsonl':
                        if digest := item.get('sha256'):
                            if sha(ROOT/historical_registry)!=digest:raise ValueError('Historical registry relocation changes bytes')
                        item['original_manifest_path']=item['path'];item['path']=historical_registry
                        item['role']='byte_identical_immutable_historical_identity_registry'
    preserve={
        'kazhydromet_hydro_history':{'verify':[hydro+'dwh-readback.json']},
        'kazhydromet_daily_climate':{'verify':[climate+'dwh-persisted-verification.json',climate+'normals-dwh-persisted-verification.json']},
        'kazhydromet_historical_climate_statistics':{'verify':[climate+'dwh-persisted-verification.json',climate+'normals-dwh-persisted-verification.json']},
        'modis_et':{'verify':[BASE+'modis-annual-et/verification.json'],'audit':[CONT+'requirement-gap-audit/modis-null-classification.json']},
        'modis_snow':{'verify':[BASE+'modis-snow-2024/verification.json'],'audit':[CONT+'requirement-gap-audit/modis-null-classification.json']},
        'hls_baseline':{'verify':[BASE+'water-indices/hls/verification.json']},
        'landsat_baseline':{'verify':[BASE+'water-indices/landsat/verification.json']},
        'hls_continuation':{'audit':[CONT+'hls-gapfill/independent-verification.json'],'verify':[CONT+'hls-gapfill/dwh-readback-verification.json']},
        'gfm_continuation':{'audit':[CONT+'water-sources/gfm-june2024/independent-verification.json'],'verify':[CONT+'water-sources/gfm-june2024/dwh-readback-verification.json']},
        'gdo_continuation':{'verify':[CONT+'water-sources/gdo-spi1-2024/dwh-readback-verification.json']},
        'water_energy_context_bundle':{'verify':[BASE+'water-energy/dwh-readback-verification.json']},
        'china_hpp':{'audit':[china+'primary-identity-review.json'],'verify':[china+'verification-readback.json']},
        'chirps_monthly':{'audit':[CONT+'chirps-context/dry-run.json'],'ingest':[CONT+'chirps-context/dwh-context-ingestion.json'],'verify':[CONT+'chirps-context/dwh-readback-verification.json']},
        'jrc_monthly_water':{'verify':[CONT+'jrc-verification/verification-readback.json']},
        'native_gfm_supplement':{'audit':[gfm_native+'supplement-dry-run.json'],'ingest':[gfm_native+'supplement-ingestion.json'],'verify':[gfm_native+'supplement-readback.json']},
        'connected_membership':{'verify':[CONT+'connected-membership/independent-readback.json']},
        'native_optical_supplement':{'audit':[native+'supplement-dry-run.json'],'ingest':[native+'supplement-ingestion.json'],'verify':[native+'supplement-readback.json']}}
    for row in rows:
        row['refresh_capability']='parameterized' if row['id'] in ('chirps_monthly','esri','jrc_monthly_water') else 'fixed_snapshot'
        row['supported_period']=row['period']
        row['refresh_notes']='Only documented CLI periods; outputs still require a versioned run path.' if row['refresh_capability']=='parameterized' else 'Current historical snapshot only; replay does not acquire a new-date window.'
        if row['id'] in REFRESH_COMMANDS:
            command,args,limits=REFRESH_COMMANDS[row['id']]
            row['new_period_refresh']={'capability':'parameterized_acquire_clean_load_verify','command':command,'arguments_template':args,'cwd':'AI-For-Energy-parser','entrypoint':'python -m src.cli','limitations':limits,'separate_from_historical_stages':True,'network_opt_in':'--allow-download','active_publication_overwrite':False}
        for phase,st in row['stages'].items():
            st['inputs']=row['artifacts'] if phase in ('audit','normalize','ingest','verify') else []
            st['preserve_paths']=preserve.get(row['id'],{}).get(phase,[])
            if phase in ('audit','verify') and st['availability']=='command':
                st['outputs']=[proof(p,'verification_receipt') for p in st['preserve_paths']]
                st['cache_policy']='always_run'
            st['depends_on']=(['acquire','normalize'] if phase=='verify' and row['id'] in ('modis_et','modis_snow','hls_baseline','landsat_baseline') else
                              ['ingest'] if phase=='verify' else ['audit','normalize'] if phase=='ingest' else ['acquire'] if phase=='audit' else [])
            if row['id']=='jrc_monthly_water' and phase=='verify':st['depends_on']=['acquire']
    registry=ROOT/'AI-For-Energy-parser/src/sources/registry.json'
    registryids={r['source_id'] for r in json.loads(registry.read_text(encoding='utf8'))}
    assert all(r['parser_registry_source_id'] is None or r['parser_registry_source_id'] in registryids for r in rows)
    payload={'schema_version':1,'captured_at':datetime.now(timezone.utc).isoformat(),'scope_id':'ili-balkhash-connected-v1',
             'stage_order':['acquire','audit','normalize','ingest','verify'],'source_ledger':proof(ledger_path),
             'parser_integration':{'registry_path':registry.relative_to(ROOT).as_posix(),'registry_sha256':sha(registry),'runtime_module':'src.orchestration.source_runtime','role':'Basin execution profile over existing parser SourceRegistry/AssetCatalog, not replacement source registry.'},
             'execution_policy':{'no_downloads_executed_by_catalog_builder':True,'no_automatic_account_creation':True,'do_not_run_all_ingests_without_dependency_order':True,'default_acquire_existing':'verify_all_output_hashes_and_skip','verify_commands_always_run':True,'historical_receipts':'Several legacy verifiers overwrite fixed receipt paths; runner must preserve immutable historical receipts or route a separate new receipt before execution.','new_periods':'Use new_period_refresh commands where present. Historical stages retain their bounded snapshots. Static products, native supplemental samples and entity reviews are not arbitrary-period data streams.'},
             'pipelines':rows,'blocked_sources':blocked}
    TARGET.write_text(json.dumps(payload,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
    print(json.dumps({'pipelines':len(rows),'blocked_or_excluded':len(blocked),'path':str(TARGET.relative_to(ROOT))}))


if __name__=='__main__':
    import argparse,sys
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scope-manifest',type=Path);p.add_argument('--output',type=Path);a=p.parse_args()
    if a.scope_manifest:
        if not a.output:p.error('New scope requires explicit --output; legacy catalog is preserved')
        sys.path.insert(0,str(ROOT))
        from scripts.scoped_water_energy_catalog import build
        print(json.dumps(build(a.scope_manifest,a.output)))
    elif a.output:p.error('--output requires --scope-manifest')
    else:main()
