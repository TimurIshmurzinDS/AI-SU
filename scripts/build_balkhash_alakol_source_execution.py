"""Reconcile source availability with the Kazakhstan-only water-energy publications."""
import json,hashlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/basin-coverage/balkhash-alakol-kz-20261118'

def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def proof(path):
    path=Path(path)
    with path.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
    return {'path':path.relative_to(ROOT).as_posix(),'sha256':sha}

def maxar_extent_audit():
    from basin_analysis_scope import load_analysis_scope
    from shapely.geometry import box
    scope=load_analysis_scope(ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    cached=ROOT/'output/basin-coverage/geoai-20261117/remaining-sources'
    catalog=cached/'maxar_catalog.response'
    links=[r for r in read(catalog)['links'] if r['rel']=='child']
    events=[]
    for link in links:
        identifier=link['href'].split('/')[-2]
        path=cached/'maxar-events'/f'{identifier}.json'
        data=read(path)
        if data['id']!=identifier:raise ValueError('Maxar collection identity mismatch')
        bboxes=data['extent']['spatial']['bbox']
        if not bboxes or any(len(b)!=4 or b[0]>b[2] or b[1]>b[3] for b in bboxes):
            raise ValueError('Unsupported Maxar extent')
        events.append({'id':identifier,'proof':proof(path),'source_url':f'https://maxar-opendata.s3.amazonaws.com/events/{identifier}/collection.json',
            'bbox_count':len(bboxes),'intersects_scope':any(box(*b).intersects(scope['basin']) for b in bboxes),
            'temporal_intervals':data['extent'].get('temporal',{}).get('interval',[])})
    result={'scope_id':scope['scope_id'],'boundary_sha256':scope['boundary_sha256'],'catalog_proof':proof(catalog),
        'checked_events':len(events),'intersecting_events':sum(e['intersects_scope'] for e in events),'events':events,
        'method':'Every published spatial bbox in all collections linked by the cached official catalog intersected with the reviewed Kazakhstan-only polygon.',
        'limitations':'Cached catalog snapshot only; no claim about subsequently published events. Disjoint collection envelopes rule out intersection; no image pixels downloaded.'}
    path=OUT/'maxar-event-extent-audit.json'
    raw=json.dumps(result,ensure_ascii=False,indent=2).encode('utf8')
    if path.exists() and path.read_bytes()!=raw:raise ValueError('Immutable Maxar audit conflict')
    if not path.exists():path.write_bytes(raw)
    return result,path

def build():
    prior=ROOT/'output/basin-coverage/continuation-20261118/source-execution.json'
    original=read(prior);scope=read(ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json')
    products={
        'hls':(['hls-gapfill/manifest.json','hls-gapfill/dwh-context-ingestion.json','hls-gapfill/independent-verification.json','hls-gapfill/remaining-qa-gaps.json'],'2024-06-01/2024-09-30'),
        'landsat':(['water-indices/landsat/manifest.json','context/landsat/ingestion.json'],'2024-06-01/2024-09-30'),
        'esri':([f'esri/esri-{y}/manifest.json' for y in range(2017,2024)]+[f'context/esri-{y}/ingestion.json' for y in range(2017,2024)],'2017/2023 annual'),
        'worldcover':(['baseline/landcover-manifest.json','context/worldcover/ingestion.json'],'2021'),
        'srtm':(['nasadem/manifest.json','context/nasadem/ingestion.json'],'February 2000 mission; NASADEM reprocessing'),
        'modis':(['modis-annual-et/manifest.json','modis-snow-2024/manifest.json','modis-context/dwh-context-ingestion.json','modis-context/dwh-readback-verification.json'],'ET 2000–2025; eight-day snow 2024'),
        'osm':(['osm/manifest.json','osm/dwh/ingestion.json'],'Provider snapshot timestamp in manifest'),
        'cems':(['gfm-june2024/manifest.json','gfm-june2024/dwh-context-ingestion.json','gfm-june2024/dwh-readback-verification.json','gdo-spi1-2024/manifest.json','gdo-spi1-2024/dwh-context-ingestion.json'],'GFM June2024; GDO SPI1 36dekads2024')}
    maxar,maxar_path=maxar_extent_audit()
    irrelevant={'dstl','scotland','sen12ms','deepsat','msbuildings','googlebuildings','gba','xview2','sen1floods','prithvi','fsq','overture','datasetsearch','ibmnasa','satin','landcoverai'}
    rows=[]
    for old in original['sources']:
        item={k:old[k] for k in ('number','id','name','official_source') if k in old}
        identifier=item['id'];item.update(scope_id=scope['scope_id'],proofs=[])
        if identifier in products:
            paths,period=products[identifier]
            for relative in paths:
                data=read(OUT/relative)
                if isinstance(data,dict):
                    if data.get('scope_id',scope['scope_id'])!=scope['scope_id']:raise ValueError('Foreign scope in source ledger')
                    if data.get('boundary_sha256',scope['boundary']['sha256'])!=scope['boundary']['sha256']:raise ValueError('Foreign boundary in source ledger')
            item.update(status='ACQUIRED_AND_RECOMPUTED_FOR_REVIEWED_SCOPE',period=period,proofs=[proof(OUT/p) for p in paths],
                completeness='Defined source period and products only; source QA/NULL remain, not complete water measurements.')
            if identifier=='osm':item.update(status='ACQUIRED_CLIPPED_SOURCE_REFERENCES',limitations='1291 source objects; no canonical identity or confirmed flow inferred; no complete object census.')
            if identifier=='srtm':item['limitations']='NASADEM is the processed SRTM-family product actually used; standalone SRTM tiles are not claimed.'
            if identifier=='cems':
                item['limitations']='GFM flood classification is not discharge/storage. GloFAS remains account/API-access dependent and was not acquired.'
                data=read(OUT/'gfm-june2024/manifest.json');zones=[r for r in data['records'] if r['zone_id']!=scope['scope_id']+'-basin']
                basin=next(r for r in data['records'] if r['zone_id']==scope['scope_id']+'-basin')
                item['gfm_quality']={'never_evaluable_zones':sum(not r['evaluable_pixels'] for r in zones),
                    'basin_source_footprint_fraction':basin['source_footprint_fraction'],'basin_evaluable_fraction':basin['evaluable_fraction'],
                    'native_files_reused':len(data['sources']),'acquisitions':data['acquisitions'],'zero_new_native_downloads':True}
            if identifier in {'hls','landsat'}:
                data=read(OUT/paths[0]);zones=[r for r in data['records'] if r['zone_id']!=scope['scope_id']+'-basin']
                item['zones_without_valid_samples']=sum(not r['valid_pixels'] for r in zones)
                item['limitations']='QA-screened mixed-date optical samples; missing zones are not filled with synthetic values and the index is not whole-basin water area.'
        elif identifier=='gfw':
            item.update(status='DEFERRED_FOREST_CHANGE_COVARIATE',reason='Forest-change data can inform runoff and land-cover change analysis; this additional covariate was excluded from the current water-energy execution. No new-scope forest-change acquisition or recomputation claimed.')
        elif identifier=='maxar':
            item.update(status='NO_INTERSECTING_EVENTS_IN_CACHED_CATALOG' if not maxar['intersecting_events'] else 'INTERSECTING_EVENTS_REQUIRE_ITEM_REVIEW',
                checked_events=maxar['checked_events'],intersecting_events=maxar['intersecting_events'],proofs=[proof(maxar_path)],
                reason=maxar['limitations'])
        elif identifier in irrelevant:
            item.update(status='IRRELEVANT_TO_CURRENT_WATER_ENERGY_EXECUTION',reason='Regional/training/model/discovery or building/POI product is not a requested basin water-energy observation; no new-scope acquisition claimed.')
        elif identifier in {'dynamicworld','gee'}:
            item.update(status='AUTH_OR_PROVIDER_ACCESS_REQUIRED_NOT_ACQUIRED',reason='No configured authenticated provider export; no source data claimed.')
        elif identifier=='pc':
            item.update(status='PLATFORM_USED',reason='Catalog and public raster access platform, not an independent measurement dataset.')
        elif identifier=='sentinel2':
            item.update(status='NOT_RECOMPUTED_STANDALONE_RGB',reason='Old transboundary RGB overviews retained as historical assets only; scoped HLS spectral products are separate and are not counted as standalone Sentinel-2 RGB acquisition.')
        else:
            item.update(status='NOT_ACQUIRED_FOR_NEW_SCOPE',reason='Earlier event-extent checks concern the old scope; no new-scope event coverage claim.')
        rows.append(item)
    extra=[]
    def add(identifier,paths,period,limitations):
        extra.append({'id':identifier,'status':'ACQUIRED_RECOMPUTED_OR_INTEGRATED','period':period,'proofs':[proof(OUT/p) for p in paths],'limitations':limitations})
    add('kazhydromet-hydro',['hydro/ingestion.json','hydro/verification.json'],'1994–2024 observed source archives','Canonical station identity and scope membership checked separately; missing values are not zero. Recent availability probes are additional evidence, not an assumed provider ceiling.')
    hydro_recent=ROOT/'AI-For-Energy-parser/storage/orchestration/hydro-refresh-runs'
    extra[-1]['recent_availability_probe']={'proofs':[proof(hydro_recent/f'kz-all100-latest-{period}'/'recent-period-verification.json') for period in ('2025','2026-to-Nov17')],
        'semantics':'All100 reviewed source posts requested for2025 and2026 throughNovember17; exact responses in receipts, not a permanent provider ceiling.'}
    add('kazhydromet-meteo',['kazhydromet-climate-additions/manifest.json','kazhydromet-climate-additions/dwh-exact-readback.json','kazhydromet-climate-additions/dwh-replay.json','kazhydromet-climate-additions/scope-station-identity-review.json','meteo-ontology/meteorological-station-entities.nt'],'Daily observed2000-01-01/2026-09-30; latest-period probes separate','38previous+4additional archive-resolved stations; Usharal daily archive identity remains unresolved. No new normals inferred.')
    recent=ROOT/'AI-For-Energy-parser/storage/orchestration/climate-refresh-runs/balkhash-alakol-kz-all42-latest2026-probe-v1'
    manifests=sorted(recent.glob('canonical-*/normalized/manifest.json'))
    if len(manifests)!=2:raise ValueError('Full42-station recent-period probe not complete')
    checked=[read(p) for p in manifests]
    if sum(d['stations'] for d in checked)!=42:raise ValueError('Recent-period station inventory differs')
    extra[-1]['recent_availability_probe']={'requested_start':'2026-10-01','requested_end':'2026-11-17','stations':42,
        'station_days':sum(d['station_days'] for d in checked),'numeric_measurements':sum(d['numeric_measurements'] for d in checked),
        'proofs':[proof(p) for p in manifests]+[proof(recent/'recent-period-verification.json')],'semantics':'Observed official responses for these station/date requests; not an assertion of permanent provider limits.'}
    add('chirps',['chirps/publication.json','chirps/dwh-readback-verification.json'],'45calendar months2023-01/2026-09','Native-grid monthly precipitation in mm; 218zone context and separate local basin aggregate, not point-gauge observations.')
    add('jrc',['jrc/manifest.json','jrc/ingestion.json'],'2023June/September and12months2024; lake masks June/September2023','Native classes with explicit no-observation, clipped historical lake polygons, no water-volume estimate.')
    add('copernicus-dem',['baseline/dem-manifest.json','context/dem/ingestion.json'],'Static GLO-90 product','Elevation context does not establish flow direction or hydropower feasibility.')
    extra.extend([
        {'id':'china-gem','status':'IRRELEVANT_OUTSIDE_KAZAKHSTAN_SCOPE','reason':'Chinese facilities are excluded from this scope; global historical canonical records are not deleted.'},
        {'id':'dahiti-balkhash','status':'AUTH_REQUIRED_NOT_ACQUIRED','proofs':[proof(ROOT/'output/basin-coverage/continuation-20261118/water-sources/endpoint-evidence.json')],'reason':'Public target page is evidence of availability, not an acquired authenticated water-level series.'},
        {'id':'grealm','status':'PUBLIC_ENDPOINT_UNAVAILABLE_AT_AUDIT','proofs':[proof(ROOT/'output/basin-coverage/continuation-20261118/water-sources/endpoint-evidence.json')],'reason':'Recorded HTTP503 public endpoint; no time series acquired and no permanent unavailability inferred.'}])
    return {'date':'2026-11-18','scope_id':scope['scope_id'],'scope':'Balkhash–Alakol management basin intersected with Kazakhstan; water-energy only',
        'scope_proof':proof(ROOT/'data/assessment_context/balkhash-alakol-kz-scope.json'),'analysis_zones':218,
        'legal_boundary_claim':False,'previous_ledger':proof(prior),'original_source_count':len(rows),'sources':rows,'additional_sources':extra,
        'availability_semantics':'Published products and explicit periods, not unlimited history or complete measurement coverage. An old source ledger is not proof of recalculation for the new boundary.'}

if __name__=='__main__':
    result=build();path=OUT/'source-execution.json';path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'path':path.relative_to(ROOT).as_posix(),'sources':len(result['sources']),'additional_sources':len(result['additional_sources']),'sha256':proof(path)['sha256']}))
