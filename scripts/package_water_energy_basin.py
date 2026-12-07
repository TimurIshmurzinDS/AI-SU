"""Create the water-energy delivery without copying unrelated POI/building layers."""
from pathlib import Path
import hashlib
import json
import sqlite3
import geopandas as gpd

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'output/basin-coverage/geoai-20261117'
OUT = BASE / 'water-energy'
LAYERS = {'basin_boundary':1,'subbasins_l7':193,'subbasins_l12':3184,
          'river_reaches':19408,'lake_polygons':731,
          'kazhydromet_hydro_stations':66,'kazhydromet_meteo_stations':38,'canonical_hpp':21}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def proof(path):
    return {'path':path.relative_to(ROOT).as_posix(),'sha256':digest(path),'bytes':path.stat().st_size}


def main():
    OUT.mkdir(exist_ok=True)
    original = BASE/'package/ili-balkhash-full-basin.gpkg'
    baseline = read(BASE/'package/manifest.json')
    if digest(original) != baseline['geopackage']['sha256']:
        raise ValueError('Baseline package changed')
    target = OUT/'ili-balkhash-water-energy.gpkg'
    hpp_path=OUT/'canonical-hpp.geojson'
    hpp_receipt=read(OUT/'canonical-hpp-verification.json')
    if digest(hpp_path)!=hpp_receipt['sha256'] or hpp_receipt['count']!=LAYERS['canonical_hpp']:
        raise ValueError('HPP source export changed')
    if hpp_receipt['boundary_sha256']!=baseline['boundary_sha256']:
        raise ValueError('HPP boundary mismatch')
    for source in hpp_receipt['sources']:
        if digest(ROOT/source['path'])!=source['sha256']:raise ValueError('Validated HPP geometry source changed')
    hpp=gpd.read_file(hpp_path)
    if len(hpp)!=LAYERS['canonical_hpp'] or not hpp.canonical_entity_id.is_unique:
        raise ValueError('HPP canonical identities not unique')
    if not target.exists():
        for layer, count in LAYERS.items():
            if layer=='canonical_hpp':continue
            frame = gpd.read_file(original,layer=layer)
            if len(frame)!=count: raise ValueError('Unexpected source layer count')
            frame.to_file(target,layer=layer,driver='GPKG')
    with sqlite3.connect(target.as_uri()+'?mode=ro',uri=True) as connection:
        existing={r[0] for r in connection.execute('SELECT table_name FROM gpkg_contents')}
    if 'canonical_hpp' not in existing:hpp.to_file(target,layer='canonical_hpp',driver='GPKG')
    packaged=gpd.read_file(target,layer='canonical_hpp').set_index('canonical_entity_id')
    expected=hpp.set_index('canonical_entity_id')
    if set(packaged.index)!=set(expected.index) or any(not packaged.loc[key].geometry.equals_exact(expected.loc[key].geometry,0) for key in expected.index):
        raise ValueError('Packaged HPP IDs/geometries differ from validated export')
    with sqlite3.connect(target.as_uri()+'?mode=ro',uri=True) as connection:
        names = {r[0] for r in connection.execute('SELECT table_name FROM gpkg_contents')}
        if names!=set(LAYERS): raise ValueError('Unexpected thematic layers')
        if connection.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise ValueError('Invalid GeoPackage')
        counts = {name:connection.execute('SELECT COUNT(*) FROM "'+name+'"').fetchone()[0] for name in names}
        if counts!=LAYERS: raise ValueError('Layer counts changed')
    payload = read(OUT/'dwh-context-payload.json')
    ingestion = read(OUT/'dwh-context-ingestion.json')
    if ingestion['status']!='APPLIED_VERIFIED': raise ValueError('DWH integration not verified')
    if ingestion.get('payload_sha256')!=digest(OUT/'dwh-context-payload.json'):
        raise ValueError('Ingestion receipt does not match current context payload')
    if not ingestion.get('fact_observation_count_unchanged') or ingestion['repeat_apply']['inserted_context']!=0:
        raise ValueError('Context-only preservation/replay not verified')
    for source in payload['source_manifests']:
        source_path=(ROOT/source['path']).resolve()
        if not source_path.is_relative_to(ROOT.resolve()) or digest(source_path)!=source['sha256']:
            raise ValueError('Source manifest changed after ingestion')
    assets=[]
    for asset in payload['assets']:
        item=proof(ROOT/asset['path'])
        if item['sha256']!=asset['sha256']: raise ValueError('Context asset changed')
        assets.append({**item,'source_url':asset['source_url'],'metadata':asset['metadata']})
    receipts=[]
    for relative in ('kazhydromet-hydro/dwh-ingestion.json','kazhydromet-climate/dwh-ingestion.json',
                     'geoai-dwh-ingestion.json','water-energy/dwh-context-ingestion.json',
                     'runtime-verification.json','live-map-docker-verification/receipt.json',
                     'water-energy/canonical-hpp-verification.json',
                     'water-energy/dwh-readback-verification.json',
                     'water-energy/root-regression-verification.json'):
        receipts.append(proof(BASE/relative))
    manifest={'date':'2026-11-17','scope_id':payload['scope_id'],
        'boundary_sha256':payload['boundary_sha256'],'theme':'water-energy',
        'geopackage':{**proof(target),'layers':counts,'sqlite_quick_check':'ok'},
        'new_context_assets':assets,'new_context_records':len(payload['records']),
        'source_manifests':payload['source_manifests'],'integration_evidence':receipts,
        'source_execution':proof(OUT/'source-execution.json'),
        'baseline_package':proof(BASE/'package/manifest.json'),
        'layout':'Paths are repository-relative. Native archives remain at source manifest paths; this is not a standalone copy of all raw bytes.',
        'exclusions':['General POIs','Building inventories','Training benchmarks','Model weights'],
        'completeness':'Defined acquired products and periods only; not all global historical products or complete Chinese gauge observations.'}
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    (OUT/'README.txt').write_text(
        'Иле-Балхашский бассейн: водно-энергетический пакет\n\n'
        'ili-balkhash-water-energy.gpkg: граница, 193 подбассейна L7, 3184 L12, '
        '19408 речных сегментов, 731 озеро/водохранилище, 66 гидропостов, '
        '38 метеостанций и 21 ГЭС с подтверждённой геометрией.\n'
        'manifest.json: проверенные файлы и контрольные суммы. Пути относительно корня проекта; '
        'исходные архивы не дублируются внутри этой папки.\n'
        'source-execution.json: статус всех 30 предложенных источников с учётом водно-энергетической темы.\n'
        'dwh-context-ingestion.json и dwh-readback-verification.json: фактическая загрузка, '
        'повтор без дублей и независимое сравнение каждой записи.\n'
        'Отчёт: docs/reports/2026-11-17-water-energy-basin-completion.md.\n'
        'Карта: http://127.0.0.1:8002 (обычная авторизация приложения).\n\n'
        'Продукты имеют разные периоды и пропуски. Полная граница не означает полное наблюдение '
        'каждой точки: строгая QA оставляет 47,11% сетки HLS и 15,27% Landsat. '
        'Спектральные индексы не являются измерениями расхода, уровня или площади воды; '
        'MODIS ET описывает сушу, не испарение с озера; снег не равен снегозапасу. '
        'Нет утверждения о загрузке всей истории всех сервисов или полном реестре китайских ГЭС и постов.\n',
        encoding='utf-8')
    print(json.dumps({'layers':counts,'assets':len(assets),'context_records':len(payload['records'])}))


if __name__=='__main__': main()
