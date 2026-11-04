"""Reproduce visually checked transcription of Kazhydromet tables; no unit conversion."""
import calendar
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
LAKE='ent_574a2e7e7c6d589ea0162d407a844559'
RESERVOIR='ent_0c28ddba5e0b5fc3b0947e281f7cb37f'


def build():
    sources=json.loads((ROOT/'AI-For-Energy-parser/storage/evidence/basin-water-resources-20261104/source-manifest.json').read_text(encoding='utf-8'))
    for s in sources:
        s['metadata_json']={'archive_bytes':s.pop('bytes'),'transcription':'Visual PDF table verification; original units retained'}
        s['document_title']='Climate characteristics in Kazakhstan in 2025, table 3.1' if s['source_id'].endswith('2025') else 'Annual hydrological data 2023, issue 7, table 2.5'
    facts=[]
    def add(entity,metric,value,unit,year,month,temporal,scope,source,locator,metadata):
        start=f'{year}-{month:02d}-01' if month else f'{year}-01-01'
        end=f'{year}-{month:02d}-{calendar.monthrange(year,month)[1]:02d}' if month else f'{year}-12-31'
        facts.append(dict(evidence_id=f'{source}:{entity}:{metric}:{scope}:{year}:{month or 0}',entity_id=entity,metric=metric,value_numeric=value,unit=unit,period_start=start,period_end=end,temporal_resolution=temporal,spatial_scope=scope,evidence_basis='OFFICIAL_REPORTED_WATER_BALANCE' if year==2025 else 'OFFICIAL_HYDROLOGICAL_REPORT',source_id=source,source_locator=locator,metadata_json=metadata))
    levels={
        LAKE:{'WEST':[341.85,341.92,341.94,341.93,341.93,341.89,341.84,341.73,341.68,341.62,341.64,341.67], 'EAST':[341.69,341.69,341.69,341.82,341.78,341.80,341.73,341.46,341.38,341.32,341.29,341.31], 'WHOLE_WATERBODY':[341.77,341.81,341.82,341.88,341.85,341.85,341.79,341.59,341.53,341.47,341.47,341.49]},
        RESERVOIR:{'WEST_SECTION_I':[477.16,477.43,478.04,478.49,478.55,478.19,477.60,476.75,476.15,476.55,477.05,477.45], 'EAST_SECTION_II':[477.15,477.39,477.98,478.49,478.54,478.19,477.67,476.77,476.15,476.51,477.03,477.46], 'WHOLE_WATERBODY':[477.16,477.41,478.01,478.49,478.55,478.19,477.64,476.76,476.15,476.53,477.04,477.46]}}
    for entity,scopes in levels.items():
        for scope,values in scopes.items():
            for month,value in enumerate(values,1): add(entity,'water_level',value,'m_Baltic',2023,month,'MONTHLY_MEAN',scope,'kazhydromet-water-resources-2023',f'PDF page 363, Table 2.5, monthly mean, {scope}, month {month}',{'vertical_datum':'Baltic height system','aggregation':'Reported waterbody/section mean; not a single gauge','not_comparable_to_station_relative_cm':True})
    rows=[
        ('ili_discharge','m3/s','MEAN',[374,264,362,501,600,690,698,565,219,213,282,241,417]),
        ('ili_inflow','million_m3','TOTAL',[1002,707,970,1342,1607,1848,1870,1513,587,570,755,645,13416]),
        ('eastern_tributaries_discharge','m3/s','MEAN',[115,103,124,216,314,216,138,100,51,82,81,83,135]),
        ('eastern_tributaries_inflow','million_m3','TOTAL',[307,248,332,560,842,560,371,267,131,219,211,222,4270]),
        ('precipitation','million_m3','TOTAL',[691,155,844,448,452,278,392,275,521,317,570,966,5909]),
        ('groundwater_inflow','million_m3','TOTAL',[0.7,0.5,0.7,1.0,1.2,1.4,1.4,1.1,0.4,0.4,0.6,0.5,10]),
        ('total_incoming','million_m3','TOTAL',[2000,1110,2146,2351,2901,2688,2634,2056,1240,1107,1537,1834,23605]),
        ('evaporation','million_m3','TOTAL',[373,324,607,578,1814,2352,2994,2899,2240,1567,956,492,17196]),
        ('delta_losses','million_m3','TOTAL',[251,177,243,336,403,463,468,379,147,143,189,162,3362]),
        ('total_outgoing','million_m3','TOTAL',[624,501,850,915,2217,2815,3463,3278,2387,1710,1145,654,20558]),
        ('storage_beginning','km3','BOUNDARY_STORAGE',[97.1,97.6,98.0,99.1,103.1,104.1,103.0,101.4,97.5,98.2,98.3,100.3,97.1]),
        ('storage_end','km3','BOUNDARY_STORAGE',[97.6,98.0,99.1,103.1,104.1,103.0,101.4,97.5,98.2,98.3,100.3,103.5,103.5]),
        ('storage_change','million_m3','REPORTED_BALANCE',[520,350,1060,4090,910,-1090,-1610,-3880,700,170,1940,3220,6380]),
        ('incoming_minus_outgoing','million_m3','REPORTED_BALANCE',[1376,609,1296,1436,685,-127,-828,-1222,-1147,-603,392,1181,3047]),
        ('signed_balance_residual','million_m3','REPORTED_BALANCE',[856,258.9,236,-2654,-225,963,782,2658,-1847,-773,-1548,-2039,-3333]),
        ('relative_balance_residual','%','REPORTED_BALANCE',[8.82,5.22,2.6,-64.8,-2.02,7.60,6.46,19.63,-146.2,-26.8,-50.7,-62.6,-3.8])]
    for row,(metric,unit,kind,values) in enumerate(rows,1):
        scope='ILI_AT_KAPSHAGAY_BALANCE_COMPONENT' if metric.startswith('ili_') else 'EASTERN_TRIBUTARIES_AGGREGATE' if metric.startswith('eastern_') else 'WHOLE_LAKE_BALANCE'
        for index,value in enumerate(values):
            month=index+1 if index<12 else None
            add(LAKE,metric,value,unit,2025,month,('MONTHLY_' if month else 'ANNUAL_')+kind,scope,'kazhydromet-climate-2025',f'PDF page 39, Table 3.1, row {row}, '+(f'month {month}' if month else 'year'),{'quality_flags':['SOURCE_REPORTS_NONZERO_WATER_BALANCE_RESIDUAL','NOT_CLOSED_BUDGET'],'reported_not_recomputed':True,'annual_rows_overlap_monthly_rows':True,'source_method':'Official reported balance includes calculated terms, not uniformly direct observations','unit_context':'Row/table unit as printed; no conversion','annual_residual_million_m3':-3333})
    return {'sources':sources,'facts':facts}


if __name__=='__main__':
    output=ROOT/'data/assessment_context/ili_balkhash_water_resources.json'
    output.write_text(json.dumps(build(),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(output)
