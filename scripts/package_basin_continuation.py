"""Publish a checked whole-basin water-energy package and per-zone coverage ledger."""
from pathlib import Path
import json
import sqlite3
import geopandas as gpd

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'output/basin-coverage/continuation-20261118'
BASE=ROOT/'output/basin-coverage/geoai-20261117'


def read(p):return json.loads(p.read_text(encoding='utf8'))


def verify_coverage_readback(path, records, zones):
    """Reject a stale existing package even when its layer counts still match."""
    frame=gpd.read_file(path,layer='water_energy_coverage_l7')
    expected={str(row['zone_id']):row for row in records}
    frame['zone_id']=frame['zone_id'].astype(str)
    if len(expected)!=len(records) or not frame.zone_id.is_unique or set(frame.zone_id)!=set(expected):
        raise ValueError('Coverage zone identities differ')
    if frame.crs!=zones.crs:
        raise ValueError('Coverage geometry CRS differs')
    geometries={str(row.HYBAS_ID):row.geometry for _,row in zones.iterrows()}
    if set(geometries)!=set(expected):
        raise ValueError('Coverage geometry identities differ')
    for _,row in frame.iterrows():
        for key,value in expected[row.zone_id].items():
            if key not in frame.columns or row[key]!=value:
                raise ValueError(f'Coverage value differs: {row.zone_id}/{key}')
        if not row.geometry.equals_exact(geometries[row.zone_id],0):
            raise ValueError(f'Coverage geometry differs: {row.zone_id}')
    return len(frame)


def main():
    import sys
    sys.path.insert(0,str(ROOT))
    from scripts.ingest_basin_geoai_context import digest
    proof=lambda p:{'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p),'bytes':p.stat().st_size}
    prior=read(BASE/'water-energy/manifest.json');original=ROOT/prior['geopackage']['path']
    if digest(original)!=prior['geopackage']['sha256']:raise ValueError('Baseline package changed')
    products={name:read(OUT/relative/'manifest.json')for name,relative in {
        'hls':'hls-gapfill','gdo':'water-sources/gdo-spi1-2024','gfm':'water-sources/gfm-june2024'}.items()}
    receipts=[];added=0
    for relative in ('hls-gapfill','water-sources/gdo-spi1-2024','water-sources/gfm-june2024'):
        folder=OUT/relative;ingestion=read(folder/'dwh-context-ingestion.json');verification=read(folder/'dwh-readback-verification.json')
        if ingestion['status']!='APPLIED_VERIFIED' or verification['status']!='VERIFIED':raise ValueError('Unverified import')
        if ingestion['payload_sha256']!=digest(folder/'dwh-context-payload.json') or verification['source_payload_sha256']!=ingestion['payload_sha256']:raise ValueError('Stale import receipt')
        payload=read(folder/'dwh-context-payload.json')
        for p in payload['source_manifests']:
            if digest(ROOT/p['path'])!=p['sha256']:raise ValueError('Source manifest changed after import')
        added+=len(payload['records']);receipts.extend([proof(folder/'manifest.json'),proof(folder/'dwh-context-ingestion.json'),proof(folder/'dwh-readback-verification.json')])
    boundary_sha=prior['boundary_sha256']
    if any(p['boundary_sha256']!=boundary_sha for p in products.values()):raise ValueError('Geometry scope changed')
    zones=gpd.read_file(original,layer='subbasins_l7');hydro=gpd.read_file(original,layer='kazhydromet_hydro_stations');meteo=gpd.read_file(original,layer='kazhydromet_meteo_stations')
    hpp=read(OUT/'canonical-hpp-verification.json')
    if hpp['sha256']!=digest(OUT/'canonical-hpp.geojson'):raise ValueError('HPP source changed')
    plants=gpd.read_file(OUT/'canonical-hpp.geojson')
    if len(plants)!=27 or not plants.canonical_entity_id.is_unique:raise ValueError('HPP identity count differs')
    def indexed(rows):return {str(r['zone_id']):r for r in rows if r['zone_id']!='ili-balkhash-full-basin'}
    hls=indexed(products['hls']['records']);gfm=indexed(products['gfm']['records'])
    latest=max(r['period_start']for r in products['gdo']['records']);gdo=indexed([r for r in products['gdo']['records']if r['period_start']==latest])
    landsat=indexed(read(BASE/'water-indices/landsat/manifest.json')['records'])
    records=[]
    for _,zone in zones.iterrows():
        identifier=str(zone['HYBAS_ID']);a=hls[identifier];f=gfm[identifier];d=gdo[identifier]
        records.append({'zone_id':identifier,'reference_feature_id':'HydroBASINS:'+identifier,
                        'hls_valid_fraction':a['valid_fraction'],'hls_footprint_fraction':a['source_footprint_fraction'],
                        'landsat_valid_fraction':landsat[identifier]['valid_fraction'],
                        'gfm_footprint_fraction':f['source_footprint_fraction'],'gfm_evaluable_fraction':f['evaluable_fraction'],
                        'gdo_latest_valid_fraction':min(1,d['valid_fraction']),'gdo_period_start':latest,
                        'reviewed_hydro_locations_intersecting':int(hydro.geometry.intersects(zone.geometry).sum()),
                        'reviewed_meteo_locations_intersecting':int(meteo.geometry.intersects(zone.geometry).sum()),
                        'canonical_hpp_points_intersecting':int(plants.geometry.intersects(zone.geometry).sum())})
    if len(records)!=193 or len({r['zone_id']for r in records})!=193:raise ValueError('Incomplete zone audit')
    coverage={'scope_id':'ili-balkhash-connected-v1','boundary_sha256':boundary_sha,'zones':records,
              'semantics':'Station/plant points intersect zone geometry; boundary points may appear in more than one zone. Point count is not temporal data completeness. Optical/radar validity refers only to acquired periods. Drought is reanalysis context, not gauge observations.',
              'periods':{k:{'start':v['period_start'],'end':v['period_end']}for k,v in products.items()}}
    (OUT/'coverage-by-zone.json').write_text(json.dumps(coverage,indent=2,allow_nan=False),encoding='utf8')
    layers={**prior['geopackage']['layers'],'canonical_hpp':27,'water_energy_coverage_l7':193}
    target=OUT/'ili-balkhash-water-energy.gpkg'
    if not target.exists():
        for layer,count in layers.items():
            if layer=='water_energy_coverage_l7':
                byid={r['zone_id']:r for r in records};frame=gpd.GeoDataFrame([dict(byid[str(row.HYBAS_ID)],geometry=row.geometry)for _,row in zones.iterrows()],crs=zones.crs)
            else:frame=plants if layer=='canonical_hpp' else gpd.read_file(original,layer=layer)
            if len(frame)!=count:raise ValueError('Layer count differs')
            frame.to_file(target,layer=layer,driver='GPKG')
    with sqlite3.connect(target.as_uri()+'?mode=ro',uri=True)as c:
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Invalid GeoPackage')
        actual={name:c.execute('SELECT COUNT(*) FROM "'+name+'"').fetchone()[0]for (name,)in c.execute('SELECT table_name FROM gpkg_contents')}
        if actual!=layers:raise ValueError('Unexpected GeoPackage contents')
    packaged=gpd.read_file(target,layer='canonical_hpp').set_index('canonical_entity_id');expected=plants.set_index('canonical_entity_id')
    if set(packaged.index)!=set(expected.index) or any(not packaged.loc[k].geometry.equals_exact(expected.loc[k].geometry,0)for k in expected.index):raise ValueError('HPP geometry changed in package')
    verified_coverage_rows=verify_coverage_readback(target,records,zones)
    manifest={'date':'2026-11-18','scope_id':'ili-balkhash-connected-v1','theme':'water-energy','boundary_sha256':boundary_sha,
              'geopackage':{**proof(target),'layers':layers},'coverage':proof(OUT/'coverage-by-zone.json'),
              'baseline_package':proof(BASE/'water-energy/manifest.json'),'additional_context_records':added,'evidence':receipts,
              'canonical_hpp':proof(OUT/'canonical-hpp-verification.json'),
              'coverage_readback':{'rows':verified_coverage_rows,'all_values_exact':True,'zone_geometry_exact':True},
              'completeness':'Complete reviewed basin geometry and193 zone inventory; source-specific periods, QA gaps, incomplete Chinese gauge/plant observations remain explicit.',
              'layout':'Paths relative to repository; native files referenced rather than copied into a standalone archive.'}
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    print(json.dumps({'status':'VERIFIED','zones':193,'hpp':27,'layers':layers,'additional_context_records':added}))


if __name__=='__main__':main()
