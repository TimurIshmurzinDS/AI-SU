"""Reconcile the original thirty sources with the narrowed water-energy scope."""
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'output/basin-coverage/geoai-20261117'


def main():
    ledger=json.loads((BASE/'package/source-execution.json').read_text(encoding='utf-8'))
    excluded={'dstl','sen12ms','deepsat','msbuildings','googlebuildings','gba','xview2',
              'sen1floods','prithvi','fsq','overture','ibmnasa','satin','landcoverai','datasetsearch'}
    for row in ledger['sources']:
        row['previous_execution_status']=row['execution_status']
        if row['id'] in excluded:
            row.update(execution_status='OUTSIDE_CURRENT_WATER_ENERGY_ACQUISITION',
                reason='No new general building/POI, benchmark or model download; prior artifacts preserved. Not an observed water-energy time series.')
        paths=[]
        if row['id'] in ('hls','landsat'):
            paths=[BASE/f"water-indices/{row['id']}/manifest.json"]
        elif row['id']=='esri':
            paths=[BASE/f'additional-rasters/esri-{year}/manifest.json' for year in range(2017,2024)]
        elif row['id']=='srtm':
            paths=[BASE/'additional-rasters/nasadem/manifest.json']
        elif row['id']=='modis':
            paths=[BASE/'modis-annual-et/manifest.json',BASE/'modis-snow-2024/manifest.json']
        if paths:
            if not all(p.is_file() for p in paths): raise ValueError('Unfinished acquisition: '+row['id'])
            row.update(execution_status='ACQUIRED_DEFINED_WATER_ENERGY_PRODUCTS',
                manifests=[p.relative_to(ROOT).as_posix() for p in paths])
            row['reason']={
                'hls':'Selected native reflectance/QA scenes, June–September2024; 300m MNDWI context, not complete historical HLS archive or water area.',
                'landsat':'Selected native reflectance/QA scenes, June–September2024; 300m MNDWI context, not complete historical Landsat archive or water area.',
                'esri':'Annual2017–2023, all five basin-intersecting source tiles/year in the selected Planetary Computer collection. Runoff covariate; later provider releases not acquired.',
                'srtm':'NASADEM reprocessing of SRTM acquisition:71 native tiles plus300m basin terrain. Original SRTMGL1 not separately acquired.',
                'modis':'Terra MOD16A3GF061 annual ET/PET2000–2025 and MOD10A2061 snow2024; source periods,QA and missing classes explicit.'}[row['id']]
        if row['id']=='maxar':
            row.update(execution_status='PUBLISHED_EVENT_EXTENTS_CHECKED_NO_INTERSECTION',
                reason='All55 published event collection extents checked; no basin intersection. This is an extent inventory, not an assertion about unpublished imagery.',
                evidence='output/basin-coverage/geoai-20261117/remaining-sources/maxar-basin-check.json')
        if row['id'] in ('dynamicworld','gee'):
            row.update(execution_status='PROVIDER_ACCESS_REQUIRED_NOT_ACQUIRED',
                reason='Earth Engine access/project setup required by the documented route; no authenticated export completed. Public catalogue is not a downloaded basin dataset.')
        if row['id']=='cems':
            row.update(execution_status='DOCUMENTATION_REVIEWED_NOT_ACQUIRED',
                reason='CEMS has separate GloFAS/GFM/drought and activated mapping products; no verified basin export completed. Do not interpret this as no basin data existing.')
        if row['id']=='gfw':
            row.update(execution_status='PRIOR_OPTIONAL_RUNOFF_CONTEXT_RETAINED',
                reason='Hansen forest-change acquisition preceded water-only clarification; kept as optional catchment context, excluded from new primary water-energy map indicators.',
                manifests=['output/basin-coverage/geoai-20261117/forest-change/manifest.json'])
        if row['id']=='osm':
            row['reason']='Prior context retained. New thematic delivery uses reviewed river/lake/reservoir/HPP entities; no new general POI acquisition.'
        if row['id']=='pc':
            row['reason']='Acquisition platform used for WorldCover, Esri, NASADEM, HLS, Landsat and MODIS; not a separate observation.'
    ledger.update(scope='Entire connected transboundary Ili–Balkhash basin; water-energy only',
        all_30_sources_downloaded=False,all_global_history_downloaded=False,
        additional_water_sources=['Kazhydromet hydro archives','Kazhydromet daily meteorology',
            'Kazhydromet historical climate statistics','CHIRPS precipitation','Copernicus DEM GLO90',
            'HydroBASINS','HydroRIVERS','HydroLAKES','JRC surface water','Existing official water-resource facts'],
        interpretation='Finite verified acquisitions. Documentation-only, access-limited and out-of-scope sources are explicit, never counted as ingested observations.')
    out=BASE/'water-energy';out.mkdir(exist_ok=True)
    (out/'source-execution.json').write_text(json.dumps(ledger,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'sources':len(ledger['sources']),'all_sources_downloaded':False}))


if __name__=='__main__':main()
