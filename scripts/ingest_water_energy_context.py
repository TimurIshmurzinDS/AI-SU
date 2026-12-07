"""Validate and register water-energy raster history as spatial context, not gauged flow."""
from pathlib import Path
from collections import defaultdict
from datetime import date, timedelta
import argparse
import json
import statistics
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.ingest_basin_geoai_context import digest, ingest, validate
BASE=ROOT/'output/basin-coverage/geoai-20261117'


def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))


def checked_rows(rows, identifiers):
    rows=[row for row in rows if row['zone_id']!='ili-balkhash-full-basin']
    if len(rows)!=len(identifiers) or {r['zone_id'] for r in rows}!=identifiers:
        raise ValueError('Missing, duplicate or foreign zone rows')
    return rows


def esri_metrics(row):
    values={f'esri_class_{c}_area_km2_sampled':(row['class_grid_area_km2'].get(str(c),0) if row['valid_pixels'] else None,'km2_sampled_300m') for c in (1,2,4,5,7,8,9,10,11)}
    values['esri_valid_fraction']=(row['valid_fraction'],'fraction')
    return values


def snow_summary(rows):
    groups=defaultdict(list)
    for row in rows:
        if row['zone_id']!='ili-balkhash-full-basin': groups[row['zone_id']].append(row)
    result={}
    for identifier, group in groups.items():
        observed=[r['snow_fraction_of_observed_land'] for r in group if r['snow_fraction_of_observed_land'] is not None]
        fractions=[r['observed_land_pixels']/r['grid_pixels'] for r in group if r['grid_pixels']]
        result[identifier]={'snow_fraction_mean':statistics.fmean(observed) if observed else None,
            'observed_fraction_mean':statistics.fmean(fractions) if fractions else None,
            'nonmissing_snow_periods':len(observed),'composite_periods':len(group)}
    return result


def et_metrics(row, start, end):
    year=date.fromisoformat(start).year
    full_year=start==f'{year}-01-01' and end==f'{year}-12-31'
    suffix='year' if full_year else 'source_period'
    unit='mm/year' if full_year else 'mm/source_period'
    return {f'modis_et_mm_{suffix}':(row['mean_et_kg_m2_year'],unit),
            f'modis_pet_mm_{suffix}':(row['mean_pet_kg_m2_year'],unit),
            'modis_valid_fraction':(row['valid_fraction'],'fraction'),
            'modis_interpolated_input_days_percent':(row['mean_interpolated_input_days_percent'],'percent')}


def water_index_metrics(row):
    if not row['valid_pixels'] and row['mndwi_mean'] is not None:
        raise ValueError('Unobserved water index cannot have a mean')
    return {'mndwi_mean':(row['mndwi_mean'],'dimensionless'),
            'mndwi_valid_fraction':(row['valid_fraction'],'fraction')}


def checked_snow_periods(periods):
    expected={(date(2024,1,1)+timedelta(days=8*i)).isoformat() for i in range(46)}
    if len(periods)!=46 or {p['period_start'] for p in periods}!=expected:
        raise ValueError('Incomplete or duplicated annual snow cycle')
    return periods


def prepare(root=ROOT):
    root=Path(root);base=root/'output/basin-coverage/geoai-20261117'
    boundary=root/'data/assessment_context/ili_balkhash_connected_basin.geojson'
    boundary_sha=digest(boundary)
    scope=read(root/'data/assessment_context/ili-balkhash-full-scope.json')
    if boundary_sha!=scope['boundary']['sha256']: raise ValueError('Boundary mismatch')
    zones_path=root/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    zone_sha=digest(zones_path);ids={str(f['properties']['HYBAS_ID']) for f in read(zones_path)['features']}
    if len(ids)!=193: raise ValueError('Expected193 zones')
    assets=[];records=[];manifests=[];verified=set()

    def verify_file(path, expected):
        p=(root/path).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file(): raise ValueError('Invalid artifact path')
        key=(str(p),expected)
        if key not in verified:
            if digest(p)!=expected: raise ValueError('Artifact checksum mismatch: '+str(path))
            verified.add(key)
        return p

    def manifest(path):
        data=read(path)
        if data['boundary_sha256']!=boundary_sha or data['zones_sha256']!=zone_sha: raise ValueError('Manifest geometry mismatch')
        for proof in data.get('sources',[])+data.get('artifacts',[]):
            verify_file(proof.get('local_path',proof.get('path')),proof['sha256'])
        manifests.append({'path':path.relative_to(root).as_posix(),'sha256':digest(path)})
        return data

    def asset(path, sha, data, manifest_path):
        p=verify_file(path,sha)
        item={'asset_id':'asset_'+sha[:32],'path':p.relative_to(root).as_posix(),'sha256':sha,'source_url':data['source_url'],
              'metadata':{'dataset_label':data.get('dataset_label',data['dataset']),'source_manifest_path':manifest_path.relative_to(root).as_posix(),
                          'source_manifest_sha256':digest(manifest_path),'boundary_sha256':boundary_sha,
                          'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','limitations':data.get('limitations',[])}}
        if any(a['asset_id']==item['asset_id'] for a in assets): raise ValueError('Ambiguous repeated asset content across periods')
        assets.append(item);return item['asset_id']

    def add(identifier, asset_id, values, data, start, end, visible, extra=None):
        for metric,(value,unit) in values.items():
            records.append({'reference_feature_id':'HydroBASINS:'+identifier,'asset_id':asset_id,'metric':metric,
                'value_numeric':value,'unit':unit,'metadata':{'dataset_label':data.get('dataset_label',data['dataset']),
                'period_start':start,'period_end':end,'display_on_map':visible,'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT',
                'resolution_m':data.get('analysis_resolution_m',data.get('resolution_m')),
                'limitations':data.get('limitations',[]),**(extra or {})}})

    for year in range(2017,2024):
        path=base/f'additional-rasters/esri-{year}/manifest.json';data=manifest(path)
        aid=asset(data['raster_path'],data['raster_sha256'],data,path)
        for row in checked_rows(data['records'],ids):add(row['zone_id'],aid,esri_metrics(row),data,f'{year}-01-01',f'{year}-12-31',year==2023,
            {'classification_cloud_class_retained':True,'not_validated_change_detection':True})
    path=base/'additional-rasters/nasadem/manifest.json';data=manifest(path);aid=asset(data['raster_path'],data['raster_sha256'],data,path)
    for row in checked_rows(data['records'],ids):
        values={f'nasadem_{key}':(row[key],'fraction' if key=='valid_fraction' else 'm') for key in ('mean_elevation_m','min_elevation_m','max_elevation_m','valid_fraction')}
        add(row['zone_id'],aid,values,data,'2000-02-11','2000-02-22',True,{'period_semantics':'SRTM mission acquisition; NASADEM later reprocessing'})

    path=base/'modis-annual-et/manifest.json';data=manifest(path)
    temporal_path=path.parent/'source-temporal-coverage.json'
    temporal_rows=read(temporal_path)
    temporal={r['year']:r for r in temporal_rows}
    years=data['actual_years']
    if len(years)!=len(set(years)) or len(temporal)!=len(temporal_rows) or set(years)!=set(temporal):raise ValueError('Incomplete or duplicated ET periods')
    manifests.append({'path':temporal_path.relative_to(root).as_posix(),'sha256':digest(temporal_path),'role':'source_temporal_coverage'})
    for year in years:
        proof=next(a for a in data['artifacts'] if a.get('year')==year)
        aid=asset(proof['path'],proof['sha256'],data,path)
        period=temporal[year];start=period['source_start'][:10];end=period['source_end'][:10]
        for row in checked_rows([r for r in data['records'] if r['year']==year],ids):
            values=et_metrics(row,start,end)
            add(row['zone_id'],aid,values,data,start,end,year==max(years),{'conversion':'1 kg/m2 water = 1 mm','not_open_water_evaporation':True,'annualized':False,'qc_semantics':'Percent growing-season days with interpolated LAI/FPAR inputs; not good-pixel fraction'})

    path=base/'modis-snow-2024/manifest.json';data=manifest(path)
    temporal_path=path.parent/'temporal-coverage.json'
    periods=checked_snow_periods(read(temporal_path))
    manifests.append({'path':temporal_path.relative_to(root).as_posix(),'sha256':digest(temporal_path),'role':'source_temporal_coverage'})
    for period in periods:
        start=period['period_start'];end=min(date.fromisoformat(start)+timedelta(days=7),date(2024,12,31)).isoformat()
        proof=next(a for a in data['artifacts'] if a.get('period_start')==start);aid=asset(proof['path'],proof['sha256'],data,path)
        for row in checked_rows([r for r in data['records'] if r['period_start']==start],ids):
            n=row['grid_pixels'];values={'modis_snow_observed_fraction':(row['snow_fraction_of_observed_land'],'fraction'),
              'modis_snow_valid_fraction':(row['observed_land_pixels']/n if n else None,'fraction'),
              'modis_snow_cloud_fraction':(row['cloud_pixels']/n if n else None,'fraction'),
              'modis_lake_ice_fraction':(row['lake_ice_pixels']/n if n else None,'fraction')}
            add(row['zone_id'],aid,values,data,start,end,False)
    summary=snow_summary(data['records'])
    summary_path=path.parent/'annual-context-summary.json'
    summary_path.write_text(json.dumps({'source_manifest_sha256':digest(path),'method':'Unweighted mean of46 eight-day maximum-extent fractions; missing snow periods excluded, no daily/SWE interpretation','zones':summary},indent=2,allow_nan=False),encoding='utf8')
    aid=asset(summary_path.relative_to(root).as_posix(),digest(summary_path),data,path)
    for identifier,row in summary.items():
        add(identifier,aid,{'modis_snow_observed_fraction_mean':(row['snow_fraction_mean'],'fraction'),
            'modis_snow_valid_fraction_mean':(row['observed_fraction_mean'],'fraction')},data,'2024-01-01','2024-12-31',True,
            {'aggregation':'Unweighted mean of8-day maximum extent fractions, not daily average or SWE','nonmissing_snow_periods':row['nonmissing_snow_periods'],'composite_periods':46})
    for provider in ('hls','landsat'):
        path=base/f'water-indices/{provider}/manifest.json';data=manifest(path)
        rasters=[a for a in data['artifacts'] if a.get('role')=='mndwi']
        if len(rasters)!=1:raise ValueError('Expected one water-index composite per source')
        proof=rasters[0];aid=asset(proof['path'],proof['sha256'],data,path)
        for row in checked_rows(data['records'],ids):
            add(row['zone_id'],aid,water_index_metrics(row),data,data['period_start'],data['period_end'],True,
                {'not_discharge_or_water_level':True,'source_footprint_fraction':row['source_footprint_fraction'],
                 'valid_pixels':row['valid_pixels'],'grid_pixels':row['grid_pixels']})
    payload={'scope_id':'ili-balkhash-connected-v1','boundary_sha256':boundary_sha,'assets':assets,'records':records,'source_manifests':manifests}
    validate(payload,root);return payload


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    payload=prepare();out=BASE/'water-energy';out.mkdir(exist_ok=True)
    (out/'dwh-context-payload.json').write_text(json.dumps(payload,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8')
    result={'status':'VERIFIED_READY','assets':len(payload['assets']),'context_records':len(payload['records'])}
    if args.apply:
        from backend.analytics.service import engine
        from sqlalchemy import text
        db=engine()
        try:
            with db.connect() as connection:
                before=connection.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
            first=ingest(payload,db,apply=True)
            repeated=ingest(payload,db,apply=True)
            with db.connect() as connection:
                after=connection.execute(text('SELECT count(*) FROM fact_observation')).scalar_one()
            result={'status':'APPLIED_VERIFIED','first_apply':first,'repeat_apply':repeated,
                    'fact_observation_count_before':before,'fact_observation_count_after':after,
                    'fact_observation_count_unchanged':before==after,
                    'payload_sha256':digest(out/'dwh-context-payload.json'),'source_manifests':payload['source_manifests']}
            if result['repeat_apply']['inserted_context']!=0:raise ValueError('Replay inserted records')
            if before!=after:raise ValueError('Observation count changed during context-only import')
        finally: db.dispose()
    (out/'dwh-context-ingestion.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))


if __name__=='__main__':main()
