"""Immutable MODIS terrestrial ET and snow context for an explicit reviewed scope."""
import argparse,hashlib,json,sys
from pathlib import Path
from datetime import date,timedelta,datetime,timezone
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.basin_analysis_scope import load_analysis_scope
from scripts.ingest_basin_geoai_context import digest,validate,ingest,source_descriptor
from scripts.ingest_water_energy_context import et_metrics,snow_summary,checked_snow_periods


def read(path):return json.loads(Path(path).read_text(encoding='utf8'))
def reference_id(identifier):return 'HydroBASINS:'+identifier if identifier.isdigit() else identifier
def zone_rows(rows,identifiers,aggregate):
    selected=[r for r in rows if r['zone_id']!=aggregate]
    if len(selected)!=len(identifiers) or {r['zone_id'] for r in selected}!=identifiers:raise ValueError('Incomplete, duplicate or foreign zone matrix')
    return selected
def immutable_json(path,data):
    raw=json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False).encode('utf8')
    if path.exists():
        if path.read_bytes()!=raw:raise ValueError('Immutable publication conflict')
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:f.write(raw)


def prepare(scope_path,base,out):
    scope=load_analysis_scope(scope_path,resolution=500);ids=set(scope['zone_ids']);assets=[];records=[];proofs=[]
    def manifest(path):
        data=read(path)
        if data.get('scope_id')!=scope['scope_id'] or data['boundary_sha256']!=scope['boundary_sha256'] or data['zones_sha256']!=digest(scope['zones_path']):raise ValueError('Manifest geometry mismatch')
        if data['zone_count']!=scope['zone_count']:raise ValueError('Zone count mismatch')
        for item in data['sources']+data['artifacts']:
            p=(ROOT/item.get('local_path',item.get('path'))).resolve()
            if not p.is_relative_to(ROOT) or digest(p)!=item['sha256']:raise ValueError('Source/artifact proof mismatch')
        proofs.append({'path':path.relative_to(ROOT).as_posix(),'sha256':digest(path)})
        return data
    def asset(path,data,manifest_path,start,end):
        sha=digest(path);identity='|'.join([scope['scope_id'],data['dataset'],start,end,sha])
        aid='asset_'+hashlib.sha256(identity.encode()).hexdigest()[:32]
        assets.append(dict(asset_id=aid,path=path.relative_to(ROOT).as_posix(),sha256=sha,source_url=data['source_url'],
            metadata={'dataset_label':data['dataset'],'source_manifest_path':manifest_path.relative_to(ROOT).as_posix(),
                'source_manifest_sha256':digest(manifest_path),'boundary_sha256':scope['boundary_sha256'],
                'period_start':start,'period_end':end,'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','limitations':data['limitations']}))
        return aid
    def add(identifier,aid,values,data,start,end,visible,extra=None):
        for metric,(value,unit) in values.items():
            records.append(dict(reference_feature_id=reference_id(identifier),asset_id=aid,metric=metric,value_numeric=value,unit=unit,
                metadata={'dataset_label':data['dataset'],'period_start':start,'period_end':end,'display_on_map':visible,
                    'measurement_basis':'RASTER_DERIVED_WATER_ENERGY_CONTEXT','resolution_m':500,'limitations':data['limitations'],**(extra or {})}))
    path=base/'modis-annual-et/manifest.json';data=manifest(path)
    temporal_path=path.parent/'source-temporal-coverage.json';temporal=read(temporal_path);by_year={r['year']:r for r in temporal};years=data['actual_years']
    if len(by_year)!=len(temporal) or set(years)!=set(by_year):raise ValueError('Annual periods mismatch')
    for year in years:
        period=by_year[year];start=period['source_start'][:10];end=period['source_end'][:10]
        proof=next(a for a in data['artifacts'] if a.get('year')==year);aid=asset(ROOT/proof['path'],data,path,start,end)
        for row in zone_rows([r for r in data['records'] if r['year']==year],ids,scope['aggregate_id']):
            add(row['zone_id'],aid,et_metrics(row,start,end),data,start,end,year==max(years),
                {'conversion':'1 kg/m2 water = 1 mm','not_open_water_evaporation':True,'annualized':False,
                 'qc_semantics':'Percent growing-season days with interpolated LAI/FPAR inputs; not good-pixel fraction'})
    path=base/'modis-snow-2024/manifest.json';data=manifest(path);periods=checked_snow_periods(read(path.parent/'temporal-coverage.json'));all_rows=[]
    for period in periods:
        start=period['period_start'];end=min(date.fromisoformat(start)+timedelta(days=7),date(2024,12,31)).isoformat()
        proof=next(a for a in data['artifacts'] if a.get('period_start')==start);aid=asset(ROOT/proof['path'],data,path,start,end)
        for row in zone_rows([r for r in data['records'] if r['period_start']==start],ids,scope['aggregate_id']):
            all_rows.append(row);n=row['grid_pixels']
            values={'modis_snow_observed_fraction':(row['snow_fraction_of_observed_land'],'fraction'),
                'modis_snow_valid_fraction':(row['observed_land_pixels']/n if n else None,'fraction'),
                'modis_snow_cloud_fraction':(row['cloud_pixels']/n if n else None,'fraction'),
                'modis_lake_ice_fraction':(row['lake_ice_pixels']/n if n else None,'fraction')}
            add(row['zone_id'],aid,values,data,start,end,False)
    summary=snow_summary(all_rows);summary_path=out/'annual-snow-summary.json'
    immutable_json(summary_path,{'source_manifest_sha256':digest(path),'zones':summary})
    aid=asset(summary_path,data,path,'2024-01-01','2024-12-31')
    for identifier,row in summary.items():
        add(identifier,aid,{'modis_snow_observed_fraction_mean':(row['snow_fraction_mean'],'fraction'),
            'modis_snow_valid_fraction_mean':(row['observed_fraction_mean'],'fraction')},data,'2024-01-01','2024-12-31',True,
            {'aggregation':'Unweighted mean of8-day maximum extent fractions, not daily average or SWE',
             'nonmissing_snow_periods':row['nonmissing_snow_periods'],'composite_periods':46})
    payload=dict(scope_id=scope['scope_id'],source=source_descriptor(scope['scope_id']),boundary_sha256=scope['boundary_sha256'],assets=assets,records=records,source_manifests=proofs)
    validate(payload,ROOT);return payload


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--scope-manifest',type=Path,required=True);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--apply',action='store_true');a=p.parse_args()
    out=a.output.resolve();payload=prepare(a.scope_manifest,a.base.resolve(),out);immutable_json(out/'dwh-context-payload.json',payload)
    result=dict(status='VALIDATED',assets=len(payload['assets']),context_records=len(payload['records']),payload_sha256=digest(out/'dwh-context-payload.json'))
    if a.apply:
        from backend.analytics.service import engine
        from sqlalchemy import text
        db=engine()
        try:
            with db.connect() as c:before=c.scalar(text('SELECT count(*) FROM fact_observation'))
            first=ingest(payload,db,apply=True);repeat=ingest(payload,db,apply=True)
            with db.connect() as c:after=c.scalar(text('SELECT count(*) FROM fact_observation'))
            if before!=after or repeat['inserted_context']!=0:raise ValueError('Context import changed observations or replay inserted')
            result.update(status='APPLIED_VERIFIED',first_apply=first,repeat_apply=repeat,fact_observation_count_before=before,fact_observation_count_after=after,source_manifests=payload['source_manifests'])
        finally:db.dispose()
    receipt=out/('dwh-context-ingestion.json' if a.apply else 'validation.json')
    if a.apply and receipt.exists():receipt=out/'attempts'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json')
    immutable_json(receipt,result)
    print(json.dumps(result))


if __name__=='__main__':main()
