"""Normalize public Kazhydromet station exports, preserving missingness and provenance."""
from pathlib import Path
from datetime import datetime
from collections import Counter,defaultdict
import argparse,csv,json,math,sys
import openpyxl
from shapely.geometry import shape,Point,mapping
from shapely.ops import unary_union
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.build_basin_geoai_rasters import digest,save,validate_zones
OUT=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate'
PROBE=ROOT/'output/basin-coverage/geoai-20261117/climate'


def numeric_value(value):
    if value is None:return None
    text=str(value).strip().replace(',','.')
    try:result=float(text)
    except ValueError:return None
    return result if math.isfinite(result) else None


def station_alias(name):
    return {'Аул N4':'Аул №4','о. Улькен Алматы':'Большое Алматинское озеро','Узынагаш':'Узунагач'}.get(name,name)


def additional_stations(features, existing_codes):
    identifiers=[f['properties']['station_id'] for f in features]
    if len(set(identifiers))!=len(identifiers):raise ValueError('Duplicate provider identity')
    return [f for f in features if f['properties']['station_id'] not in existing_codes]


def prepare(scope_manifest=None, output=None, additions_only=False):
    global OUT
    if scope_manifest is not None:
        if output is None or Path(output).exists() or Path(output).resolve().is_relative_to(ROOT/'output/basin-coverage/geoai-20261117'):
            raise ValueError('New scope requires isolated new output')
    if output is not None:OUT=Path(output).resolve()
    from scripts.basin_analysis_scope import load_analysis_scope
    scope=load_analysis_scope(scope_manifest)
    boundary=scope['boundary_path'];basin=scope['basin'];zones=scope['zones']
    unresolved=[]
    stations=json.loads((PROBE/'meteo-map-stations.json').read_text(encoding='utf8'))
    options=next(x['options'] for x in json.loads((PROBE/'all-station-options.json').read_text(encoding='utf8'))['selects'] if x['id']=='stn_vb')
    regions=json.loads((PROBE/'region-station-options.json').read_text(encoding='utf8'))
    lookup=defaultdict(list)
    for option in options.values():lookup[option['label']].append(option)
    features=[]
    for station in stations:
        point=Point(station['lon'],station['lat'])
        if not basin.covers(point):continue
        name=station['options']['label'][3:];alias=station_alias(name);candidates=lookup[alias]
        basis='EXACT_SOURCE_NAME' if name==alias else 'REVIEWED_SOURCE_NAME_VARIANT'
        if len(candidates)>1:
            region='KZ-KAR' if 'Карагандинская область' in station['popup'] else 'KZ-ABA' if 'Абайская область' in station['popup'] else None
            candidates=[c for c in candidates if region and c['value'] in regions[region]]
            basis='EXACT_NAME_AND_SOURCE_REGION'
        if len(candidates)!=1:
            if scope_manifest is None:raise ValueError('Unresolved station identity: '+name)
            unresolved.append({'map_name':name,'coordinates':[station['lon'],station['lat']],'reason':'NO_UNIQUE_OFFICIAL_ARCHIVE_OPTION','candidates':candidates});continue
        station_id=candidates[0]['value']
        memberships=sorted(identifier for identifier,z in zip(scope['zone_ids'],zones) if shape(z['geometry']).covers(point))
        if not memberships:raise ValueError('No station zone')
        features.append({'type':'Feature','id':'kazhydromet-meteo:'+station_id,'geometry':mapping(point),
            'properties':{'station_id':station_id,'map_name':name,'archive_name':alias,'zone_id':memberships[0],
                'identity_basis':basis,'source_popup':station['popup'],'coordinate_source_url':'http://ecodata.kz:3838/app_persona/',
                'archive_source_url':'http://ecodata.kz:3838/dm_climat_ru/','canonical_entity_id':None}})
    if len({f['id'] for f in features})!=len(features):raise ValueError('Duplicate mapped station identity')
    features.sort(key=lambda f:f['id'])
    save(OUT/'scope-station-identity-review.json',{'scope_id':scope['scope_id'],'boundary_sha256':digest(boundary),'resolved_stations':features,'unresolved_stations':unresolved})
    existing_proof=None
    if additions_only:
        existing_path=ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate/basin-meteo-stations.geojson'
        existing_proof={'path':str(existing_path.relative_to(ROOT)),'sha256':digest(existing_path)}
        existing=json.loads(existing_path.read_text(encoding='utf8'))['features']
        features=additional_stations(features,{f['properties']['station_id'] for f in existing})
    save(OUT/'basin-meteo-stations.geojson',{'type':'FeatureCollection','features':features})
    save(OUT/'station-request-plan.json',{'scope_id':scope['scope_id'],'scope_manifest_path':str(scope['manifest_path'].relative_to(ROOT)),'scope_manifest_sha256':digest(scope['manifest_path']),'existing_station_proof':existing_proof,'boundary_sha256':digest(boundary),'station_count':len(features),
        'requested_start':'1900-01-01','requested_end':'2026-11-17','frequency':'daily',
        'parameters':'ALL_12_OFFERED_DAILY_GROUPS','stations':[f['properties'] for f in features],
        'station_map_source_sha256':digest(PROBE/'meteo-map-stations.json'),'station_options_sha256':digest(PROBE/'all-station-options.json')})
    if scope_manifest is not None:
        sys.path.insert(0,str(ROOT/'AI-For-Energy-parser'))
        from src.graph import vocab
        registry=[]
        for feature in features:
            props=feature['properties'];code=props['station_id'];identifier='ent_kazhydromet_meteo_'+code
            registry.append(dict(source_namespace='kazhydromet-public-daily-meteorology',station_id=code,
                canonical_entity_id=identifier,entity_iri=vocab.ID_BASE+'entity/'+identifier,
                entity_type='meteorological_station',ontology_class=vocab.ENTITY_CLASS_BY_TYPE['meteorological_station'],
                canonical_name=props['archive_name'],coordinates=feature['geometry']['coordinates'],zone_id=props['zone_id']))
        save(OUT/'dwh-station-identity-registry.json',registry)
        proofs=[PROBE/'meteo-map-stations.json',PROBE/'all-station-options.json',PROBE/'region-station-options.json',
                OUT/'dwh-station-identity-registry.json',OUT/'scope-station-identity-review.json',scope['manifest_path']]
        save(OUT/'station-provenance-manifest.json',{'scope_id':scope['scope_id'],'station_count':len(registry),
            'artifacts':[{'path':str(p.relative_to(ROOT)),'sha256':digest(p)} for p in proofs]})
    print(json.dumps({'prepared_stations':len(features)}))


PARAMETERS=[
 ('air_temperature_mean','degC'),('air_temperature_max','degC'),('air_temperature_min','degC'),
 ('soil_surface_temperature_mean','degC'),('soil_surface_temperature_max','degC'),('soil_surface_temperature_min','degC'),
 ('dewpoint_temperature_min','degC'),('vapour_pressure_mean','hPa'),('relative_humidity_mean','percent'),('relative_humidity_min','percent'),
 ('saturation_deficit_mean','hPa'),('saturation_deficit_max','hPa'),('station_pressure','hPa'),('sea_level_pressure','hPa'),
 ('cloud_amount_total','provider_points'),('cloud_amount_lower','provider_points'),('wind_speed_mean','m/s'),('wind_speed_max_8_observations','m/s'),('wind_speed_absolute_max','m/s'),
 ('precipitation_sum','mm'),('soil_surface_state','provider_code'),('snow_cover_state','provider_code'),('snow_depth','cm')]


def normalize():
    plan=json.loads((OUT/'station-request-plan.json').read_text(encoding='utf8'))
    receipts=json.loads((OUT/'download-receipts.json').read_text(encoding='utf8'))
    by_id={r['station_id']:r for r in receipts['downloads']}
    wide=OUT/'daily-observations.csv';long=OUT/'daily-measurements.csv'
    coverage=[];headers=None;total_days=total_values=0;parameter_counts=Counter()
    with wide.open('w',encoding='utf-8-sig',newline='') as w,long.open('w',encoding='utf-8-sig',newline='') as l:
        wc=csv.writer(w);lc=csv.writer(l)
        wc.writerow(['station_id','date','source_sha256']+[p[0] for p in PARAMETERS])
        lc.writerow(['station_id','date','parameter_id','value','unit','raw_value','source_sha256'])
        for station in plan['stations']:
            identifier=station['station_id'];proof=by_id[identifier];path=ROOT/proof['local_path']
            if digest(path)!=proof['sha256']:raise ValueError('Source export hash mismatch')
            workbook=openpyxl.load_workbook(path,read_only=True,data_only=True);sheet=workbook['Data'];rows=sheet.iter_rows(values_only=True)
            current=list(next(rows))
            if headers is None:headers=current
            if current!=headers or len(current)!=25:raise ValueError('Source variable columns changed')
            dates=set();counts=Counter();missing=Counter();raw_tokens=Counter()
            for row in rows:
                if row[0]!=station['archive_name']:raise ValueError('Downloaded station identity mismatch')
                date=row[1].date().isoformat() if isinstance(row[1],datetime) else str(row[1])[:10]
                if date in dates:raise ValueError('Duplicate station date')
                dates.add(date);wc.writerow([identifier,date,proof['sha256']]+list(row[2:]))
                for (parameter,unit),value in zip(PARAMETERS,row[2:]):
                    numeric=numeric_value(value)
                    if numeric is None:
                        missing[parameter]+=1
                        if value is not None and str(value).strip():raw_tokens[str(value).strip()]+=1
                        continue
                    lc.writerow([identifier,date,parameter,numeric,unit,value,proof['sha256']]);counts[parameter]+=1;parameter_counts[parameter]+=1;total_values+=1
            workbook.close();total_days+=len(dates)
            coverage.append({'station_id':identifier,'station_name':station['archive_name'],'zone_id':station['zone_id'],
                'actual_start':min(dates) if dates else None,'actual_end':max(dates) if dates else None,'station_days':len(dates),
                'valid_measurement_counts':dict(counts),'missing_or_non_numeric_counts':dict(missing),'non_numeric_source_tokens':dict(raw_tokens),
                'source_sha256':proof['sha256'],'source_path':proof['local_path']})
            print(json.dumps({'normalized':identifier,'days':len(dates),'measurements':sum(counts.values())}),flush=True)
    save(OUT/'parameters.json',[{'parameter_id':key,'unit':unit,'source_column':headers[i+2]} for i,(key,unit) in enumerate(PARAMETERS)])
    save(OUT/'station-coverage.json',coverage)
    artifacts={name:{'path':str((OUT/name).relative_to(ROOT)),'sha256':digest(OUT/name)} for name in ['basin-meteo-stations.geojson','station-request-plan.json','download-receipts.json','daily-observations.csv','daily-measurements.csv','parameters.json','station-coverage.json']}
    manifest={'dataset':'Kazhydromet public meteorological database','source_url':'http://ecodata.kz:3838/dm_climat_ru/',
        'station_coordinate_source_url':'http://ecodata.kz:3838/app_persona/','scope_id':plan.get('scope_id'),'scope_manifest_path':plan.get('scope_manifest_path'),'scope_manifest_sha256':plan.get('scope_manifest_sha256'),'boundary_sha256':plan['boundary_sha256'],
        'requested_start':plan['requested_start'],'requested_end':plan['requested_end'],'frequency':'daily',
        'stations':len(coverage),'station_days':total_days,'numeric_measurements':total_values,'parameter_count':len(PARAMETERS),
        'parameter_measurement_counts':dict(parameter_counts),'actual_start':min(r['actual_start'] for r in coverage if r['actual_start']),
        'actual_end':max(r['actual_end'] for r in coverage if r['actual_end']),'sources':receipts['downloads'],'station_coverage':coverage,'artifacts':artifacts,
        'license':'Public viewing/download offered; redistribution license not stated by endpoint',
        'limitations':['Kazakhstan provider stations only; no Chinese or Kyrgyz station archive claimed.',
            'Full connected-basin polygon used for station selection; only station points observed, no spatial coverage completeness claim.',
            'Requested period is 1900 through retrieval date; actual source dates and variable missingness reported separately.',
            'Blank/star/non-numeric values excluded from numeric long table and preserved in raw Excel and wide CSV; never converted to zero.',
            'Codes retain provider-code units; no categorical values reinterpreted as physical measurements.',
            'Station coordinate archive uses a separate official map; three reviewed name variants and two region-disambiguated names recorded.',
            'No canonical entity identity inferred; importer must use stable provider station ID and reviewed identity bridge.']}
    save(OUT/'manifest.json',manifest);print(json.dumps({'complete':True,'stations':len(coverage),'station_days':total_days,'measurements':total_values}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true');parser.add_argument('--scope-manifest',type=Path);parser.add_argument('--output',type=Path);parser.add_argument('--additions-only',action='store_true');args=parser.parse_args()
    if args.prepare:prepare(args.scope_manifest,args.output,args.additions_only)
    else:
        if args.output:OUT=args.output.resolve()
        normalize()
