"""Keep climatological reference statistics separate from dated observations."""
import csv,json
from pathlib import Path
from scripts.build_basin_climate import ROOT,OUT,PROBE,numeric_value,station_alias
from scripts.build_basin_geoai_rasters import save,digest

def name_key(name):return station_alias(name.strip().replace('Aлматы','Алматы').replace('Kеген','Кеген').replace('Алматы (Кам.пл.)','Алматы (Камен.плато)')).casefold()
def main():
    stations=json.loads((OUT/'basin-meteo-stations.geojson').read_text())['features']
    regions=json.loads((PROBE/'region-station-options.json').read_text())
    receipts=json.loads((OUT/'normals-download-receipts.json').read_text())['downloads']
    rows=[];outcomes=[];matched=set()
    for receipt in receipts:
        source=ROOT/receipt['local_path']
        if digest(source)!=receipt['sha256']:raise ValueError('Source hash mismatch')
        data=json.loads(source.read_text());temp=receipt['table_id']=='spr_temp_01'
        for raw in data['rows']:
            candidates=[s for s in stations if s['properties']['station_id'] in regions[receipt['region']] and name_key(s['properties']['archive_name'])==name_key(raw[0])]
            if len(candidates)>1:raise ValueError('Ambiguous station normal')
            outcomes.append(dict(table_id=receipt['table_id'],region=receipt['region'],source_station_name=raw[0],matched_station_code=candidates[0]['properties']['station_id'] if candidates else None,identity_basis='OFFICIAL_REGION_AND_REVIEWED_NAME_VARIANT' if candidates else None,status='MATCHED_ACTIVE_BASIN_STATION' if candidates else 'NOT_MATCHED_TO_ACTIVE_BASIN_STATION'))
            if not candidates:continue
            code=candidates[0]['properties']['station_id'];matched.add(code)
            expected=14 if temp else 16
            if len(raw)!=expected:raise ValueError('Unexpected table columns')
            periods=[f'month_{m:02}' for m in range(1,13)]+['annual']+([] if temp else ['cold_season_Nov_Mar','warm_season_Apr_Oct'])
            for period,value in zip(periods,raw[1:]):
                numeric=numeric_value(value)
                if numeric is None:continue
                rows.append(dict(station_id=code,source_station_name=raw[0],parameter_id='air_temperature_climatological_mean' if temp else 'precipitation_climatological_mean_sum',period=period,value=numeric,unit='degC' if temp else 'mm',statistical_period='STATION_OPENING_THROUGH_2020_VARIABLE_HISTORY',source_table_id=receipt['table_id'],source_sha256=receipt['sha256'],source_path=receipt['local_path']))
    target=OUT/'climate-reference-statistics.csv'
    with target.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    save(OUT/'normals-station-outcomes.json',outcomes)
    methodology=ROOT/'AI-For-Energy-parser/storage/evidence/kazhydromet_climate/normals/methodology.json'
    save(OUT/'normals-manifest.json',dict(dataset='Kazhydromet climate reference statistics',source_url='http://ecodata.kz:3838/app_persona/',boundary_sha256=json.loads((OUT/'manifest.json').read_text())['boundary_sha256'],stations=len(matched),numeric_statistics=len(rows),sources=receipts,methodology={'path':str(methodology.relative_to(ROOT)),'sha256':digest(methodology)},artifacts={p.name:{'path':str(p.relative_to(ROOT)),'sha256':digest(p)} for p in [target,OUT/'normals-station-outcomes.json']},limitations=['Historical statistical reference; no artificial daily observation dates assigned.','Source methodology uses station opening through2020 for temperature and precipitation; station-specific start dates not supplied in these tables.','Matched only against38 basin active stations using official regional lists and recorded name variants; closed stations not spatially assessed.','No claim of standard1991-2020 normals or all climate-cadastre tables.']))
    print(json.dumps({'stations':len(matched),'statistics':len(rows)}))
if __name__=='__main__':main()
