"""Verify and package full-basin data for desktop GIS; no external publication."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output/basin-coverage/geoai-20261117/package'


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verified_file(root, path, expected):
    result = Path(root) / path
    if not result.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError('Artifact path outside project')
    if digest(result) != expected:
        raise ValueError(f'Artifact checksum mismatch: {path}')
    return result


def verified_zone_records(rows, expected):
    identifiers = [r['zone_id'] for r in rows if r['zone_id'] != 'ili-balkhash-full-basin']
    if set(identifiers) != set(expected) or len(identifiers) != len(expected):
        raise ValueError('Missing, duplicate or foreign zone records')
    return {r['zone_id']: r for r in rows if r['zone_id'] != 'ili-balkhash-full-basin'}


def read(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def package_geojson_lines(source, output, layer):
    """Keep memory bounded for million-feature building layers."""
    import geopandas as gpd
    batch, total = [], 0
    with Path(source).open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            feature = json.loads(line)
            for key,value in list(feature['properties'].items()):
                if isinstance(value,(dict,list)):
                    feature['properties'][key] = json.dumps(value,ensure_ascii=False)
            batch.append(feature)
            if len(batch) >= 10000:
                gpd.GeoDataFrame.from_features(batch,crs='EPSG:4326').to_file(output,layer=layer,driver='GPKG',geometry_type='Unknown',mode='a' if total else 'w')
                total += len(batch)
                batch = []
                if total % 100000 == 0:
                    print(json.dumps({'layer':layer,'packaged_features':total}),flush=True)
    if batch:
        gpd.GeoDataFrame.from_features(batch,crs='EPSG:4326').to_file(output,layer=layer,driver='GPKG',geometry_type='Unknown',mode='a' if total else 'w')
        total += len(batch)
    return total


def main():
    import geopandas as gpd
    import pyogrio
    OUT.mkdir(parents=True, exist_ok=True)
    scope = read('data/assessment_context/ili-balkhash-full-scope.json')
    boundary = verified_file(ROOT, scope['boundary']['path'], scope['boundary']['sha256'])
    reference = read('data/assessment_context/ili-balkhash-full-reference.json')
    if reference['boundary_sha256'] != scope['boundary']['sha256']:
        raise ValueError('Reference boundary mismatch')
    package = OUT / 'ili-balkhash-full-basin.gpkg'
    staging = OUT / 'ili-balkhash-full-basin.partial.gpkg'
    # Only replace this script's generated staging artifact, never source data.
    staging.unlink(missing_ok=True)
    gpd.read_file(boundary).to_file(staging, layer='basin_boundary', driver='GPKG')
    artifacts = []
    zone_frame = None
    for artifact in reference['artifacts']:
        path = verified_file(ROOT, artifact['path'], artifact['sha256'])
        frame = gpd.read_file(path)
        if len(frame) != artifact['count']:
            raise ValueError('Reference feature count mismatch')
        layer = {'HydroRIVERS':'river_reaches', 'HydroLAKES':'lake_polygons'}.get(artifact['source_name'], f"subbasins_l{artifact['level']}")
        frame.to_file(staging, layer=layer, driver='GPKG')
        artifacts.append({'layer':layer, 'count':len(frame), 'source_path':artifact['path'], 'source_sha256':artifact['sha256']})
        if artifact['source_name'] == 'HydroBASINS' and artifact['level'] == 7:
            zone_frame = frame.copy()
    if zone_frame is None:
        raise ValueError('No L7 zones')
    identifiers = {str(x) for x in zone_frame['HYBAS_ID']}
    if len(identifiers) != 193:
        raise ValueError('Expected 193 distinct zones')
    layers = []
    for kind in ('dem','landcover'):
        manifest_path = f'output/geoai-baseline/{kind}-manifest.json'
        manifest = read(manifest_path)
        if manifest['boundary_sha256'] != scope['boundary']['sha256']:
            raise ValueError('Raster boundary mismatch')
        verified_file(ROOT, manifest.get('zones_path','output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'), manifest['zones_sha256'])
        rows = verified_zone_records(manifest['records'], identifiers)
        raster = verified_file(ROOT, manifest['raster_path'], manifest['raster_sha256'])
        for source in manifest['sources']:
            raw_path = source.get('local_path') or f"AI-For-Energy-parser/storage/evidence/geoai_baseline/{kind}/{source['item_id']}.tif"
            verified_file(ROOT, raw_path, source['sha256'])
        shutil.copy2(raster, OUT / raster.name)
        shutil.copy2(ROOT / manifest_path, OUT / f'{kind}-manifest.json')
        keys = ['valid_fraction','mean_elevation_m','min_elevation_m','max_elevation_m'] if kind == 'dem' else ['valid_fraction']
        for key in keys:
            zone_frame[f'{kind}_{key}'] = [rows[str(x)].get(key) for x in zone_frame['HYBAS_ID']]
        if kind == 'landcover':
            for code in (10,20,30,40,50,60,70,80,90,95,100):
                zone_frame[f'lc_{code}_sample_km2'] = [rows[str(x)]['class_grid_area_km2'].get(str(code),0) for x in zone_frame['HYBAS_ID']]
        layers.append({'dataset':manifest['dataset'], 'path':raster.name,'sha256':manifest['raster_sha256'],
                       'analysis_resolution_m':300,'zone_count':len(rows),
                       'minimum_zone_valid_fraction':min(r['valid_fraction'] for r in rows.values()),
                       'source_tiles_verified':len(manifest['sources'])})
    rgb_path = ROOT / 'output/geoai-baseline/sentinel2-rgb-manifest.json'
    if rgb_path.exists():
        rgb = json.loads(rgb_path.read_text(encoding='utf-8'))
        if rgb['boundary_sha256'] != scope['boundary']['sha256']:
            raise ValueError('RGB boundary mismatch')
        rgb_rows = verified_zone_records(rgb['records'], identifiers)
        for key in ('raster','scene_index'):
            path = verified_file(ROOT, rgb[f'{key}_path'], rgb[f'{key}_sha256'])
            shutil.copy2(path, OUT / path.name)
        for source in rgb['sources']:
            verified_file(ROOT, source['local_path'], source['sha256'])
        shutil.copy2(rgb_path, OUT / rgb_path.name)
        if rgb.get('preview_path'):
            preview = verified_file(ROOT,rgb['preview_path'],rgb['preview_sha256'])
            shutil.copy2(preview,OUT/preview.name)
        zone_frame['rgb_available_fraction'] = [rgb_rows[str(x)]['valid_fraction'] for x in zone_frame['HYBAS_ID']]
        layers.append({'dataset':rgb['dataset'],'path':Path(rgb['raster_path']).name,'sha256':rgb['raster_sha256'],
                       'analysis_resolution_m':rgb['resolution_m'],'zone_count':len(rgb_rows),
                       'minimum_zone_valid_fraction':min(r['valid_fraction'] for r in rgb_rows.values()),
                       'source_scenes_verified':len(rgb['sources']),
                       'semantics':'VISUAL_RGB_NOT_CLOUD_FREE_REFLECTANCE'})
    osm_path = ROOT / 'output/basin-coverage/geoai-20261117/osm/manifest.json'
    osm_summary = None
    if osm_path.exists():
        osm = json.loads(osm_path.read_text(encoding='utf-8'))
        if osm['boundary_sha256'] != scope['boundary']['sha256']:
            raise ValueError('OSM boundary mismatch')
        folder = osm_path.parent.relative_to(ROOT)
        verified_file(ROOT, folder / 'overpass-response.json', osm['raw_sha256'])
        osm_file = verified_file(ROOT, folder / 'basin-osm-context.geojson', osm['geojson_sha256'])
        osm_features = json.loads(osm_file.read_text(encoding='utf-8'))['features']
        if len(osm_features) != osm['basin_features']:
            raise ValueError('OSM count mismatch')
        for feature in osm_features:
            props = feature['properties']
            tags = props.pop('tags')
            props['tags_json'] = json.dumps(tags,ensure_ascii=False)
            for key in ('name','place','waterway','power','plant:source','generator:source','water','landuse'):
                props[key.replace(':','_')] = tags.get(key)
        gpd.GeoDataFrame.from_features(osm_features,crs='EPSG:4326').to_file(staging,layer='osm_context',driver='GPKG')
        shutil.copy2(osm_path,OUT/'osm-manifest.json')
        osm_summary = {'records':len(osm_features),'layer':'osm_context','license':'ODbL-1.0',
                       'attribution':'© OpenStreetMap contributors','census_completeness':None,
                       'skipped_geometry_records':len(osm['skipped_geometry_elements'])}
    places_path = ROOT / 'output/basin-coverage/geoai-20261117/places/manifest.json'
    places_summary = None
    if places_path.exists():
        places = json.loads(places_path.read_text(encoding='utf-8'))
        if places['boundary_sha256'] != scope['boundary']['sha256']:
            raise ValueError('Places boundary mismatch')
        verified_file(ROOT,places['zones_path'],places['zones_sha256'])
        for artifact in places['artifacts'].values():
            verified_file(ROOT,artifact['path'],artifact['sha256'])
        rows = read(places['artifacts']['zone-counts.json']['path'])
        counts = verified_zone_records(rows,identifiers)
        poi_features = read(places['artifacts']['basin-places.geojson']['path'])['features']
        if len(poi_features) != places['basin_places'] or len({f['properties']['id'] for f in poi_features}) != len(poi_features):
            raise ValueError('Place count or identity mismatch')
        if sum(row['place_count'] for row in rows) != len(poi_features):
            raise ValueError('Places zonal totals mismatch')
        for feature in poi_features:
            for key,value in list(feature['properties'].items()):
                if isinstance(value,(dict,list)):
                    feature['properties'][key] = json.dumps(value,ensure_ascii=False)
        gpd.GeoDataFrame.from_features(poi_features,crs='EPSG:4326').to_file(staging,layer='overture_places',driver='GPKG')
        zone_frame['overture_place_count'] = [counts[str(x)]['place_count'] for x in zone_frame['HYBAS_ID']]
        shutil.copy2(places_path,OUT/'places-manifest.json')
        places_summary = {'records':len(poi_features),'layer':'overture_places','release':places['release'],
                          'source_country_counts':places['address_country_counts'],'census_completeness':None,
                          'attribution_url':places['license_url']}
    zone_frame.to_file(staging, layer='subbasin_environment_300m', driver='GPKG')
    station_archives = []
    hydro_archive = ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-hydro/manifest.json'
    if hydro_archive.exists():
        archive = json.loads(hydro_archive.read_text(encoding='utf-8'))
        if archive['boundary_sha256'] != scope['boundary']['sha256']:
            raise ValueError('Hydrological archive boundary mismatch')
        destination = OUT/'kazhydromet-hydro'
        destination.mkdir(exist_ok=True)
        for source in archive['raw_sources']:
            verified_file(ROOT,source['path'],source['sha256'])
        source = archive['registry_source']
        verified_file(ROOT,source['path'],source['sha256'])
        for artifact in archive['artifacts']:
            path = verified_file(ROOT,artifact['path'],artifact['sha256'])
            shutil.copy2(path,destination/path.name)
            if path.name == 'stations.geojson':
                frame = gpd.read_file(path)
                for col in frame.columns:
                    if col != 'geometry':
                        frame[col] = frame[col].map(lambda x:json.dumps(x,ensure_ascii=False) if isinstance(x,(dict,list)) else x)
                frame.to_file(staging,layer='kazhydromet_hydro_stations',driver='GPKG')
        shutil.copy2(hydro_archive,destination/'manifest.json')
        station_archives.append({'name':'Kazhydromet public hydrological history','manifest':'kazhydromet-hydro/manifest.json',
                                 'sha256':digest(hydro_archive),'geometry_sha256':next(a['sha256'] for a in archive['artifacts'] if Path(a['path']).name=='stations.geojson'),
                                 'live_dwh_ingestion_claimed':False})
    climate_archive = ROOT/'output/basin-coverage/geoai-20261117/kazhydromet-climate/manifest.json'
    if climate_archive.exists():
        archive = json.loads(climate_archive.read_text(encoding='utf-8'))
        if archive['boundary_sha256'] != scope['boundary']['sha256']:
            raise ValueError('Meteorological archive boundary mismatch')
        destination = OUT/'kazhydromet-climate'
        destination.mkdir(exist_ok=True)
        for source in archive['sources']:
            verified_file(ROOT,source['local_path'],source['sha256'])
        for artifact in archive['artifacts'].values():
            path = verified_file(ROOT,artifact['path'],artifact['sha256'])
            shutil.copy2(path,destination/path.name)
            if path.name == 'basin-meteo-stations.geojson':
                frame = gpd.read_file(path)
                for col in frame.columns:
                    if col != 'geometry':
                        frame[col] = frame[col].map(lambda x:json.dumps(x,ensure_ascii=False) if isinstance(x,(dict,list)) else x)
                frame.to_file(staging,layer='kazhydromet_meteo_stations',driver='GPKG')
        shutil.copy2(climate_archive,destination/'manifest.json')
        station_archives.append({'name':'Kazhydromet public meteorological history','manifest':'kazhydromet-climate/manifest.json',
                                 'sha256':digest(climate_archive),'numeric_measurements':archive['numeric_measurements'],
                                 'geometry_sha256':archive['artifacts']['basin-meteo-stations.geojson']['sha256'],
                                 'live_dwh_ingestion_claimed':False})
        normals_path=climate_archive.parent/'normals-manifest.json'
        if normals_path.exists():
            normals=json.loads(normals_path.read_text(encoding='utf-8'))
            if normals['boundary_sha256'] != scope['boundary']['sha256']:
                raise ValueError('Climate statistics boundary mismatch')
            for proof in normals['sources']+[normals['methodology']]:
                verified_file(ROOT,proof.get('path',proof.get('local_path')),proof['sha256'])
            for artifact in normals['artifacts'].values():
                path=verified_file(ROOT,artifact['path'],artifact['sha256'])
                shutil.copy2(path,destination/path.name)
            shutil.copy2(normals_path,destination/'normals-manifest.json')
    zone_frame.drop(columns='geometry').to_csv(OUT / 'subbasin_environment_300m.csv', index=False, encoding='utf-8-sig')
    geometry_inputs={'reference':artifacts,'boundary':scope['boundary']['sha256'],
        'zone_summary_sha256':digest(OUT/'subbasin_environment_300m.csv'),
        'osm_sha256':osm['geojson_sha256'] if osm_summary else None,
        'places_sha256':places['artifacts']['basin-places.geojson']['sha256'] if places_summary else None,
        'stations':[a['geometry_sha256'] for a in station_archives]}
    geometry_input_sha256=hashlib.sha256(json.dumps(geometry_inputs,sort_keys=True).encode()).hexdigest()
    previous=read(OUT/'manifest.json') if (OUT/'manifest.json').exists() else {}
    if (package.exists() and previous.get('geometry_input_sha256')==geometry_input_sha256
            and previous.get('geopackage',{}).get('sha256')==digest(package)):
        staging.unlink()
    else:
        staging.replace(package)
    actual = {name:int(pyogrio.read_info(package, layer=name)['features']) for name,_ in pyogrio.list_layers(package)}
    if actual['subbasin_environment_300m'] != 193 or actual['river_reaches'] != 19408:
        raise ValueError('GIS package roundtrip count mismatch')
    buildings_summary = None
    buildings_path = ROOT / 'output/basin-coverage/geoai-20261117/buildings/manifest.json'
    if buildings_path.exists():
        buildings = json.loads(buildings_path.read_text(encoding='utf-8'))
        if buildings['boundary_sha256'] != scope['boundary']['sha256'] or not buildings['complete_selected_tile_download']:
            raise ValueError('Incomplete or mismatched building extraction')
        verified_zone_records(buildings['zones'],identifiers)
        for source_proof in buildings['sources']+[buildings['index_provenance']]:
            verified_file(ROOT,source_proof['local_path'],source_proof['sha256'])
        source = verified_file(ROOT,buildings['footprints_path'],buildings['footprints_sha256'])
        building_package = OUT / 'microsoft-building-footprints.gpkg'
        building_receipt = OUT / 'microsoft-building-package-receipt.json'
        cached = json.loads(building_receipt.read_text(encoding='utf-8')) if building_receipt.exists() else {}
        if not (building_package.exists() and cached.get('format_version')==2 and cached.get('source_sha256')==buildings['footprints_sha256'] and cached.get('gpkg_sha256')==digest(building_package)):
            temporary = OUT / 'microsoft-building-footprints.partial.gpkg'
            temporary.unlink(missing_ok=True)
            count = package_geojson_lines(source,temporary,'microsoft_buildings')
            if count != buildings['retained_unique_clipped_features']:
                raise ValueError('Building package count mismatch')
            temporary.replace(building_package)
            save(building_receipt,{'format_version':2,'source_sha256':buildings['footprints_sha256'],'gpkg_sha256':digest(building_package),'records':count})
        count = int(pyogrio.read_info(building_package,layer='microsoft_buildings')['features'])
        if count != buildings['retained_unique_clipped_features']:
            raise ValueError('Building roundtrip count mismatch')
        shutil.copy2(buildings_path,OUT/'microsoft-buildings-manifest.json')
        buildings_summary = {'records':count,'path':building_package.name,'sha256':digest(building_package),
                       'manifest_sha256':digest(buildings_path),
                             'tile_envelope_fraction':buildings['tile_envelope_fraction_of_basin'],
                             'provider_regions':buildings['selected_provider_regions'],
                             'census_completeness':None,'license':buildings['license']}
    gba_summary = None
    gba_path = ROOT / 'output/basin-coverage/geoai-20261117/buildings/gba-odbl/manifest.json'
    if gba_path.exists():
        gba = json.loads(gba_path.read_text(encoding='utf-8'))
        if gba['boundary_sha256'] != scope['boundary']['sha256'] or not gba['complete_selected_file_download']:
            raise ValueError('Incomplete or mismatched GBA extraction')
        verified_zone_records(gba['zones'],identifiers)
        for source_proof in gba['sources']+[gba['index_provenance']]:
            verified_file(ROOT,source_proof['local_path'],source_proof['sha256'])
        source = verified_file(ROOT,gba['footprints_path'],gba['footprints_sha256'])
        gba_package = OUT / 'gba-odbl-building-footprints.gpkg'
        receipt = OUT / 'gba-building-package-receipt.json'
        cached = json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}
        if not (gba_package.exists() and cached.get('format_version')==2 and cached.get('source_sha256')==gba['footprints_sha256'] and cached.get('gpkg_sha256')==digest(gba_package)):
            temporary = OUT / 'gba-odbl-building-footprints.partial.gpkg'
            temporary.unlink(missing_ok=True)
            count = package_geojson_lines(source,temporary,'gba_odbl_buildings')
            if count != gba['retained_features']:
                raise ValueError('GBA package count mismatch')
            temporary.replace(gba_package)
            save(receipt,{'format_version':2,'source_sha256':gba['footprints_sha256'],'gpkg_sha256':digest(gba_package),'records':count})
        count = int(pyogrio.read_info(gba_package,layer='gba_odbl_buildings')['features'])
        if count != gba['retained_features']:
            raise ValueError('GBA roundtrip count mismatch')
        shutil.copy2(gba_path,OUT/'gba-buildings-manifest.json')
        gba_summary = {'records':count,'path':gba_package.name,'sha256':digest(gba_package),
                       'manifest_sha256':digest(gba_path),
                       'source_files':len(gba['sources']),'license':gba['license'],
                       'census_completeness':None,'cross_source_deduplication':False,
                       'attribution':gba['attribution']}
    tables = []
    for filename in ('ili_balkhash_precipitation.json','ili_balkhash_jrc_manifest.json','ili_balkhash_population_manifest.json','ili_balkhash_water_resources.json'):
        path = ROOT / 'data/assessment_context' / filename
        payload = json.loads(path.read_text(encoding='utf-8'))
        boundary_sha = payload.get('geometry_sha256', payload.get('boundary_sha256'))
        if boundary_sha is not None and boundary_sha != scope['boundary']['sha256']:
            raise ValueError('Context boundary mismatch')
        if filename == 'ili_balkhash_water_resources.json':
            for source in payload['sources']:
                verified_file(ROOT,source['local_path'],source['sha256'])
        shutil.copy2(path, OUT / filename)
        observations = payload.get('observations', payload.get('records', payload.get('facts', [])))
        tables.append({'path':filename,'sha256':digest(path),'records':len(observations),
                       'dataset':payload.get('dataset'),'periods':payload.get('months',payload.get('completed_months',payload.get('years',sorted({r['month'] for r in observations if 'month' in r}))))})
    catalogs = []
    for collection in ('sentinel-2-l2a','landsat-c2-l2'):
        manifest_path = ROOT / f'output/basin-coverage/geoai-20261117/catalogs/{collection}/manifest.json'
        if not manifest_path.exists():
            continue
        entry = json.loads(manifest_path.read_text(encoding='utf-8'))
        if entry['boundary_sha256'] != scope['boundary']['sha256'] or not entry['complete_pagination']:
            raise ValueError('Incomplete or mismatched satellite catalogue')
        verified_file(ROOT,entry['items_path'],entry['items_sha256'])
        for page in entry['pages']:
            verified_file(ROOT,page['path'],page['sha256'])
        verified_zone_records(entry['zones'],identifiers)
        shutil.copy2(manifest_path,OUT/f'{collection}-catalog-manifest.json')
        catalogs.append({'collection':collection,'items':entry['basin_unique_items'],
                         'period':entry['period'],'footprint_fraction':entry['basin_footprint_fraction'],
                         'downloaded_imagery':False})
    audit = ROOT / 'docs/reports/2026-11-17-geoai-source-audit.json'
    shutil.copy2(audit, OUT / audit.name)
    execution = []
    acquired = {
        'worldcover': ('DOWNLOADED_NATIVE_TILES_AND_DERIVED_GRID', f"{layers[1]['source_tiles_verified']} native 2021 source tiles and 300 m sampled basin grid"),
        'pc': ('PLATFORM_CATALOG_USED', 'WorldCover catalogue used; platform is not an independent observation layer'),
    }
    if rgb_path.exists():
        acquired['sentinel2'] = ('DOWNLOADED_DERIVED_RGB_OVERVIEWS', f"{len(rgb['sources'])} scene overviews; 300 m visual mosaic, not all native multispectral assets")
    for entry in catalogs:
        if entry['collection']=='landsat-c2-l2':
            acquired['landsat'] = ('CATALOG_ONLY',f"{entry['items']} basin-intersecting scene records; pixel assets not downloaded")
    if osm_summary:
        acquired['osm'] = ('DOWNLOADED_CLIPPED_CONTEXT', f"{osm_summary['records']} map records; geometry omissions listed, census completeness unknown")
    if places_summary:
        acquired['overture'] = ('DOWNLOADED_SPATIAL_QUERY', f"{places_summary['records']} POIs; country coverage uneven, census completeness unknown")
    if buildings_summary:
        acquired['msbuildings'] = ('DOWNLOADED_AVAILABLE_BASIN_TILES_PARTIAL_PROVIDER_COVERAGE',
                                  f"{buildings_summary['records']} clipped footprints; country partitions do not establish complete basin building coverage")
    if gba_summary:
        acquired['gba'] = ('DOWNLOADED_ODBL_SUBSET_SUPPLEMENT',f"{gba_summary['records']} separate source footprints; no cross-source deduplication or full detection completeness claim")
    for source in json.loads(audit.read_text(encoding='utf-8'))['sources']:
        state,reason = acquired.get(source['id'],(
            'EXCLUDED_REGIONAL_DATA' if source['recommendation']=='exclude_geography' else
            'NOT_A_BASIN_OBSERVATION_LAYER' if source['recommendation'] in {'model_only','training_only','discovery_only'} else
            'AUDITED_NOT_ACQUIRED', source['notes']))
        execution.append({'number':source['number'],'id':source['id'],'name':source['name'],
                          'execution_status':state,'reason':reason,'official_source':source['evidence_url']})
    save(OUT/'source-execution.json',{'date':'2026-11-17','sources':execution,
         'additional_acquired_sources':['Copernicus DEM GLO-90','CHIRPS v3'],
         'existing_verified_sources':['HydroBASINS','HydroRIVERS','HydroLAKES','JRC Global Surface Water','WorldPop'],
         'all_30_sources_downloaded':False})
    save(OUT / 'manifest.json', {'schema_version':'ili-balkhash-geoai-package/v1',
         'geometry_input_sha256':geometry_input_sha256,
         'boundary_sha256':scope['boundary']['sha256'], 'scope':'Entire reviewed connected drainage; Kazakhstan, China and headwaters across state boundaries',
         'geopackage':{'path':package.name,'sha256':digest(package),'layers':actual},
         'reference_artifacts':artifacts,'new_raster_layers':layers,'context_tables':tables,
         'zone_summary':{'path':'subbasin_environment_300m.csv','sha256':digest(OUT/'subbasin_environment_300m.csv'),'records':193},
         'osm_context':osm_summary,'overture_places':places_summary,'microsoft_buildings':buildings_summary,
         'gba_buildings':gba_summary,'satellite_catalogs':catalogs,'station_archives':station_archives,
         'observational_coverage_complete':False,
         'limitations':['A full processing footprint is not full valid satellite observation.',
                        'Landcover areas are coarse nearest-neighbour sampled estimates.',
                        'Gridded precipitation is not measured river flow.',
                        'All 30 proposed sources are audited; models and incompatible regional data are not basin observations.']})
    (OUT / 'README.txt').write_text(
        'ИЛИ–БАЛХАШ: ВЕСЬ СВЯЗАННЫЙ ВОДОСБОР\n\n'
        'Откройте ili-balkhash-full-basin.gpkg и файлы *-basin-300m.tif в QGIS.\n'
        'GeoPackage: граница, 193 подбассейна L7, 3184 L12, 19408 речных сегментов, 731 полигон озёр и сводная таблица среды.\n'
        'Включены Карaтал, Аксу, Лепсы, Аягоз, Или и верховья за пределами Казахстана. Алаколь — отдельный водосбор и исключён.\n'
        'Рельеф Copernicus GLO-90 и земной покров WorldCover 2021 приведены к обзорной сетке 300 м EPSG:6933.\n'
        'Сетка 300 м не сохраняет исходную детализацию 10 м WorldCover. Площади классов — выборочная оценка.\n'
        'Sentinel-2 RGB — обзорная разновременная мозаика за июнь–сентябрь 2024, с облаками и тенями; это не отражательная способность.\n'
        'Растр scene-index связывает каждый пиксель RGB с исходной сценой в sentinel2-rgb-manifest.json.\n'
        'OSM: © OpenStreetMap contributors, ODbL-1.0, https://www.openstreetmap.org/copyright. Полнота реального реестра неизвестна; возможны дубли объектов.\n'
        'Overture Places: лицензии и происхождение каждой записи сохранены в sources; https://docs.overturemaps.org/attribution/. Покрытие стран неравномерно.\n'
        'Дополнительные GeoPackage зданий открываются отдельно: Microsoft (CDLA-Permissive-2.0) и GBA ODbL (GlobalBuildingAtlas, Zhu et al.; OpenStreetMap contributors; Microsoft).\n'
        'Контуры зданий из двух источников могут дублироваться: их количества нельзя складывать как число уникальных построек. Полнота обнаружения неизвестна.\n'
        'Таблицы осадков, JRC и населения сохранены отдельно с исходной метаинформацией.\n'
        'JRC: отсутствие наблюдения зимой не означает отсутствие воды. Полнота наземных измерений не заявляется.\n'
        'Исходные растры и каталоги хранятся отдельно в проекте, пути и хэши указаны в манифестах.\n', encoding='utf-8')
    print(json.dumps({'package':str(package),'verified_layers':actual,'rasters':layers},ensure_ascii=True),flush=True)


if __name__ == '__main__':
    main()
