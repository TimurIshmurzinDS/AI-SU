# Earth Observation import and water observations

## Назначение

Спутниковый импорт встроен в общий AI-Su Data Lake и ingestion jobs. Исходный растр не превращается в SQL-таблицу пикселей: Raw/Bronze хранит source manifest, файловое хранилище — исходные и производные растры, DWH — компактные метрики и lineage. EO-площадь является вычисленным наблюдением поверхности воды на дату съёмки, а не исходным утверждением, объёмом воды или автоматически научно подтверждённой величиной.

Путь пользователя: **Data Lake → Спутниковые данные → локальные файлы или Copernicus → preview → план → фоновая job → таблица → CSV / EDA / карта**. Automation показывает те же satellite jobs; расписания автоматически не создаются.

## Поддерживаемый ввод

- GeoTIFF/COG: `.tif`, `.tiff`;
- Sentinel-2 JP2 как согласованный набор файлов с явным mapping и metadata;
- STAC Item JSON с разрешёнными assets;
- зарегистрированные результаты поиска Copernicus Data Space `sentinel-2-l2a`.

Не поддерживаются Sentinel-1, Landsat, NetCDF/HDF5, произвольный SAFE ZIP и массовая выгрузка бассейна. Произвольный TIFF не считается Sentinel-2, первые каналы не считаются B03/B08, а время загрузки не становится временем съёмки.

Для локального набора обязательны `acquisition_datetime`, CRS, явные green/nir asset+band, `scale`, `offset` и подтверждение радиометрии. Quality layer необязателен, но его отсутствие отражается в качестве. Preview показывает реальный формат, размер, CRS, extent, width/height, число/типы каналов, NoData, scale/offset, STAC scene ID и blockers. Недостающие сведения дают metadata-only регистрацию или blocker, но не фиктивное observation.

STAC JSON не может открывать локальные пути, URL с credentials/query string или произвольные hosts. Разрешены только проверенные CDSE HTTPS/S3 assets. Preview каталога не читает raster windows.

## Copernicus Data Space

Публичный STAC discovery не требует ключа. Для чтения B03/B08/SCL из `s3://eodata/...` нужны серверные CDSE S3 credentials:

```dotenv
EO_PROVIDER_ENABLED=true
EO_PROVIDER=copernicus_stac
CDSE_STAC_URL=https://stac.dataspace.copernicus.eu/v1
CDSE_S3_ENDPOINT=eodata.dataspace.copernicus.eu
CDSE_S3_ACCESS_KEY=
CDSE_S3_SECRET_KEY=
```

Секреты хранятся только в ignored `.env`/secret store и передаются в scoped `rasterio.Env`; frontend, API responses, jobs и отчёты их не сериализуют. Sentinel Hub, Google Earth Engine, OAuth client и платный EO API не используются.

Поиск и обработка разделены. UI discovery возвращает не более двух сцен; пользователь явно выбирает одну сцену для одной job. Адаптер имеет абсолютный предел 12 результатов, рабочий import endpoint — 2. Raster window ограничен 4 000 000 пикселей на канал. Небольшой массив результата не гарантирует такой же объём сетевого трафика GDAL range requests.

## Нормализация и радиометрия

Локальный и Copernicus input сходятся в одну модель `scene → assets → processing run → artifacts → observations`. Идентичность run включает scene, canonical entity, checksum AOI, версию метода, threshold, quality policy, mapping и радиометрию. Повтор идентичного запуска возвращает cache hit и не создаёт дубли.

Профиль `ndwi-b03-b08-v3` использует reflectance:

`NDWI = (B03 - B08) / (B03 + B08)`.

Для Sentinel-2 L2A processing baseline берётся из STAC metadata, а если CDSE его не вернул — из официального Sentinel product identifier вида `..._N0511_...`. Для baseline до 4.00 применяется `scale=0.0001, offset=0`; начиная с 4.00 — `scale=0.0001, offset=-0.1` (BOA additive offset). Если профиль нельзя подтвердить, обработка блокируется `RADIOMETRY_METADATA_REQUIRED`. У локальных файлов значения всегда являются сохранённым пользовательским утверждением, а не догадкой системы.

B03/B08 согласуются по CRS/transform и интерполируются билинейно; категориальный SCL — только nearest-neighbour. Политика `s2-scl-invalid-0-1-3-8-9-10-11-v1` исключает no-data, saturation, cloud shadow, cloud/cirrus и snow/ice. NoData, NaN/Inf и нулевой знаменатель исключаются. AOI маскируется по polygon, площадь вычисляется геодезически, не в квадратных градусах. Полностью непригодная AOI даёт `NULL` и `NO_VALID_PIXELS_AFTER_QUALITY_MASK`; пригодный результат без обнаруженной воды может иметь настоящий ноль.

## Метрики

| Metric | Определение | Знаменатель / unit |
|---|---|---|
| `ndwi_mean` | средний NDWI пригодных пикселей AOI | valid AOI pixels, unit `1` |
| `water_area_valid_aoi_km2` | площадь классифицированной воды в валидно наблюдаемой части AOI | valid observed AOI, `km2` |
| `water_fraction_valid` | water pixels / valid pixels | valid AOI pixels, `0..1` |
| `valid_coverage_fraction` | valid pixels / покрытая сценой часть AOI | scene-covered AOI, `0..1` |
| `scene_coverage_fraction` | площадь AOI внутри footprint сцены | canonical AOI, `0..1` |

`measurement_scope` сохраняет роль AOI. Sampling area не переименовывается в полный водоём и не экстраполируется. `quality_status` описывает пригодность по политике; `scientific_validation_status=COMPUTED_UNVALIDATED` прямо отделяет технически успешный расчёт от независимой научной валидации. Старый DN-профиль V2 сохранён для аудита как `SUPERSEDED_UNCALIBRATED / INVALIDATED_PROCESSING_PROFILE`.

## Хранение и интеграция

- source manifests: `AI-For-Energy-parser/storage/bronze/manifests/earth_observation_source/`;
- operational catalog/jobs: `backend/data/processed/eo/` и `backend/data/processed/jobs/` (runtime, ignored);
- GeoJSON: `data/derived_gis/derived_vectors/`;
- GeoTIFF mask: `data/derived_gis/processed_raster/`;
- DWH: `eo_scene`, `eo_source_asset`, `eo_processing_run`, `eo_derived_artifact`, `fact_eo_observation`; `vw_eo_water_observations` содержит только пригодные актуальные результаты, а `vw_eo_water_observations_audit` — полную историю, включая superseded/invalidated запуски;
- воспроизводимый CSV: `.runtime/eo/eo_water_observations_example.csv`; формат примера — `docs/examples/eo_water_observations_example.csv`.

GraphDB получает только компактные связи provenance, не пиксели. DWH, file catalog и GraphDB публикуются с reconciliation, поэтому частичный сбой показывается явно. Карта открывает существующий GeoJSON через авторизованный transport; статический QGIS project не переписывается (`dynamic_qgis_publication=false`). Agent Hub по умолчанию читает только опубликованные observations и не запускает дорогую job.

## API и права

Чтение использует действующую authentication model. Upload, discovery, start и retry требуют platform admin.

- `POST /api/eo/imports/upload`, `GET /api/eo/imports/previews/{id}`;
- `POST /api/eo/imports/discover`, `GET /api/eo/imports/scenes`;
- `POST /api/eo/imports/plan`, `POST /api/eo/imports/jobs`, `POST /api/eo/imports/jobs/{id}/retry`;
- `GET /api/ingestion/jobs` для состояния/прогресса;
- `GET /api/eo/observations` с pagination/filter; по умолчанию возвращает только актуальные `USABLE` observations, а `include_history=true` включает явно обозначенный аудит;
- `GET /api/eo/observations.csv` с тем же current-by-default контрактом, опциональным `include_history=true` и защитой текстовых полей от formula injection;
- `GET /api/eo/artifacts/{id}` для связанного слоя карты.

Переход из спутниковой таблицы в EDA передаёт выбранную метрику. EDA применяет metric filter к запросу и строит одну фактическую точку на дату съёмки; разные метрики одной сцены не интерпретируются как временная динамика. Карта и Agent Hub также используют актуальную выборку и сохраняют видимое предупреждение `COMPUTED_UNVALIDATED`.

## Проверка

```powershell
.\.venv\Scripts\python.exe -m pytest backend/eo -q
.\.venv\Scripts\python.exe -m pytest backend/ingestion/test_ingestion.py backend/test_data_snapshot.py backend/test_source_inventory_consistency.py -q
.\AI-For-Energy-parser\.venv\Scripts\python.exe -m pytest AI-For-Energy-parser/tests/test_eo_catalog_ingestion.py -q
cd frontend
npm run build
node --experimental-strip-types --test src/pages/eoSelection.test.mjs
```

### Национальный аудит покрытия

Команда `satellite-coverage-audit` читает подготовленный JSON-снимок и ничего не загружает и не пересчитывает. Она всегда публикует отдельные показатели для всех восьми водохозяйственных бассейнов Казахстана: канонические объекты, готовые AOI, найденные сцены, обработанные, пригодные и научно валидированные продукты. Дубликаты артефактов, продукты без канонического объекта, объекты без AOI и недоступный провайдер являются явными blockers; при любом из них статус `READY` не выставляется.

```powershell
cd AI-For-Energy-parser
.\.venv\Scripts\python.exe -m src.cli satellite-coverage-audit `
  --snapshot storage/audit/satellite_coverage_input.json `
  --output storage/audit/satellite_product_coverage.json
```

Входной снимок содержит массивы `basin_entities`, `canonical_entities`, `aois`, `scenes`, `products`, `blockers` и булево поле `provider_available`. Выход стабилен и пригоден для CI/production gate: `readiness.required_basin_count` всегда равен 8, а `zero_coverage_basins` не скрывает бассейны без данных.

Offline suite создаёт маленький реальный GeoTIFF и проверяет rasterio path, metadata preview, explicit mapping, однократный scale/offset, NDWI, blocker неизвестной радиометрии и idempotency. Live‑пример и точные результаты описаны в `SATELLITE_IMPORT_IMPLEMENTATION_REPORT_2026-10-08.txt`. Он является техническим smoke test, не reference-mask validation.

## Научные ограничения

Общая облачность сцены не равна качеству AOI. SCL и NDWI не заменяют ручную/reference-mask валидацию. Площадь поверхности не даёт объём без батиметрии и кривой уровень–площадь–объём. Совпадение с DWH временным рядом не доказывает причинность. Сравнивать следует только одинаковые AOI checksum, scope, method/profile и совместимые quality statuses.
