# Earth Observation / QGIS: пилот Ile–Balkhash

## Зачем это нужно

EO даёт наблюдение границы водной поверхности на дату съёмки. Это другой тип evidence, чем показания гидропоста в DWH и связи сущностей в GraphDB. Совместное представление не доказывает причинности и не превращает площадь в объём.

## Текущая архитектура и ограничения QGIS

До изменения карта показывала DWH/GraphDB-точки и read-only WMS от QGIS Server. Проект `qgis/energy_kz.qgz` — статический snapshot; Docker монтирует `qgis/` в QGIS Server read-only. Безопасного runtime-регистратора новых слоёв там нет. Поэтому производные EO-векторы сохраняются как QGIS-совместимый GeoJSON, маска как GeoTIFF, а во frontend временно показываются через авторизованный backend и Leaflet. Имеющиеся WMS-слои не переписываются. `dynamic_qgis_publication=false` возвращается API явно.

Поток: вопрос → EvidenceRequirementAnalyzer (`EARTH_OBSERVATION`, `SPATIAL`, при необходимости `NUMERIC`, `TEMPORAL`) → GraphDB canonical entity → проверенный полигон AOI → типизированный GeospatialActionPlan → bounded STAC discovery → AOI-window B03/B08/SCL → NDWI → mask → GeoJSON/GeoTIFF + ComputationRecord → EvidenceItem → sufficiency/Decision Agent → карта. Произвольные Python/QGIS-выражения от LLM не исполняются.

## Provider и настройки

### Copernicus Data Space credentials

STAC discovery (`https://stac.dataspace.copernicus.eu/v1/search`) reads scene
metadata without S3 keys. Sentinel-2 L2A band assets are normally
`s3://eodata/...` JP2 files; opening B03/B08 raster windows requires a
separate CDSE S3 access/secret key pair and the
`eodata.dataspace.copernicus.eu` endpoint. The keys are read only on the
server and passed into a scoped `rasterio.Env`; no global AWS configuration,
OAuth client, Sentinel Hub, or Google Earth Engine is used.

Configure the ignored local `.env` (never `.env.example`) or a deployment
secret store with `EO_PROVIDER_ENABLED=true`, `EO_PROVIDER=copernicus_stac`,
`CDSE_S3_ACCESS_KEY`, and `CDSE_S3_SECRET_KEY`. The old
`EO_COPERNICUS_ENABLED` remains a fallback only if `EO_PROVIDER_ENABLED` is
unset. The existing encrypted per-user credential UI is designed for a
single LLM API secret, so this server-side S3 pair is intentionally separate.
Do not paste secrets into CLI arguments, logs, browser localStorage or Git.

`GET /api/eo/status` reports configuration and the last sanitized live
probe (valid for 24 hours): `DISABLED`, `CONFIGURED`, `STAC_REACHABLE`,
`ASSET_ACCESS_READY`, or `ERROR`. It makes no implicit network call. A single
explicit bounded probe can be run with `python -m backend.eo.smoke --live`:
one STAC result in a non-scientific TEST_AOI and at most two 32×32 raster
window reads (B03/B08). The TEST_AOI is never published as evidence or
canonical geometry. GDAL may perform multiple HTTP range requests internally;
the exact transferred bytes are not guaranteed by the 32×32 array size.

Provider readiness is independent of AOI readiness. In particular:
Copernicus provider `ASSET_ACCESS_READY` + missing validated Bestyubinsk
polygon = scientific execution `MISSING_GEOMETRY` / blocked. A point, bbox,
or visual approximation must never be promoted to reservoir shoreline.

`EOProviderAdapter` задаёт методы `search_scenes`, `get_scene_metadata`, `resolve_assets`, `fetch_aoi_window`, `healthcheck`. Реализация `CopernicusDataSpaceAdapter` использует актуальный [Copernicus Data Space STAC API](https://documentation.dataspace.copernicus.eu/APIs/STAC.html): коллекция `sentinel-2-l2a`, `POST https://stac.dataspace.copernicus.eu/v1/search`, AOI `intersects`, интервал дат и limit ≤ 12. Структуру ключей B03_10m/B08_10m/SCL_20m сверяли с [официальным примером миграции к STAC](https://documentation.dataspace.copernicus.eu/notebook-samples/geo/migration_of_opensearch_to_stac_guide.html). `eo:cloud_cover` относится к сцене, а не гарантирует чистоту конкретного AOI.

По умолчанию `EO_COPERNICUS_ENABLED=false`; `GET /api/eo/status` не делает внешнего запроса. Для реального выполнения нужны доступный AOI-полигон и COG/GeoTIFF asset на разрешённом CDSE HTTPS-host. CDSE S3 asset без явно настроенного доступа останавливается `S3_ASSET_ACCESS_NOT_CONFIGURED`; удалённые JP2/другие не-COG не скачиваются целиком, а останавливаются `REMOTE_NON_COG_ASSET_NOT_SUPPORTED`. Таким образом наличие STAC metadata само по себе не означает готовность live-обработки.

## AOI и объём данных

`resolve_canonical_aoi` принимает canonical IRI и проверенную spatial representation. Для озера или водохранилища это исходный Polygon/MultiPolygon физической геометрии; точка, подпись и bbox не становятся береговой линией. Для реки используется отдельный `EO_ANALYSIS_ZONE`: 500-метровый геодезический коридор в пределах 9 км от воспроизводимого опорного участка проверенной именованной линии. Коридор — пилотная зона поиска surface water, а не берег реки и не утверждение о полной площади реки. Polygon проверяется по топологии, площади (≤ 5000 км²), raster bbox (≤ 400 км² при лимите 4 млн 10-метровых пикселей) и широкому screening bbox пилота; bbox бассейна не является AOI отдельного объекта. Именованные геометрии пилота сохранены как ограниченный Raw Overpass snapshot с source IDs и ODbL provenance; HydroRIVERS остаётся неназванным reference-слоем и не связывается с canonical-сущностями по принципу ближайшей линии.

Поиск максимум 12 сцен на уровне адаптера; контролируемое V1-выполнение использует не более 2 STAC search и 2 сцен, окно около выбранной даты ±7 суток; растр ≤ 4 млн пикселей на канал. Rasterio/GDAL читает окно AOI; B08 и SCL приводятся к сетке B03 методом nearest. Произвольные host/URL не принимаются. `data/derived_gis/` ограничен квотой 1 ГБ; удаление старого cache пока сознательно не автоматизировано, чтобы не удалять научные результаты. Строгий лимит *переданных удалённым сервером байт* и end-to-end processing timeout сейчас не доказаны: до такого контроля live-режим следует считать пилотным.

## NDWI и площадь

NDWI=(B03−B08)/(B03+B08). Порог — явный параметр `[-1,1]`, default `0`, не физическая константа. Деление на ноль, NaN и nodata исключаются. Если доступна SCL, классы 0/1/3/8/9/10/11 исключаются как no-data, saturation, shadow, cloud/cirrus/snow. Если SCL отсутствует, cloud-маска **не выдумывается**; evidence помечается частичным. Вода: `NDWI > threshold` и валидный пиксель внутри AOI. Маска полигонализуется и строго пересекается с AOI. Площадь вычисляется геодезически на WGS84 в м², не в градусах EPSG:4326. Coverage fraction, excluded pixels, threshold и policy записываются в ComputationRecord.

Сравнение двух дат использует один canonical AOI и тот же threshold/method: Δ=S_B−S_A; относительное изменение Δ/S_A лишь при S_A≠0. Это surface-water extent, не volume. Для объёма необходимы проверенные уровень, батиметрия и кривая уровень–площадь–объём. Даже согласованные тенденции EO и DWH не доказывают причину изменения.

## Provenance / Data Lake / Evidence

`data/derived_gis/derived_vectors/eo-*.geojson` содержит производный вектор; `processed_raster/eo-*.tif` — маску 0/1/255 (не-вода/вода/исключено). Рядом с GeoJSON — provenance JSON: scene ID, canonical entity, geometry ID через ComputationRecord, алгоритм/порог, acquisition time, CRS, checksum, дата создания. В **существующий** `AI-For-Energy-parser/storage/bronze/manifests/earth_observation/` записывается совместимый с `SourceAsset` манифест: `source_origin=api`, внешняя ссылка и metadata. Это не второй каталог и не запись EO-выводов в canonical KG как первичных фактов. Большие растр-данные не помещаются в PostgreSQL.

Decision Pipeline подключает EO-bridge после обычного retrieval: если вопрос требует EO, он пытается разрешить единственную canonical сущность, строит action plan и при включённом provider вызывает детерминированный расчёт. Если нет полигона, даты, единственной сущности, снимка или доступа к asset, `earth_observation` содержит `PARTIAL` и причину, а sufficiency получает missing reason. EO EvidenceItem отмечен как `COMPUTED`; при SCL/coverage gaps он partial. Запрос про объём дополнительно принудительно остаётся `PARTIAL` и получает предупреждение о запрете вывода объёма из площади. LLM-синтез не является вычислителем NDWI или площади.

## API и карта

Авторизованные маршруты: `GET /api/eo/status`, `POST /api/eo/plan`, `POST /api/eo/execute`, `GET /api/eo/artifacts`, `GET /api/eo/artifacts/{id}`. Plan не обращается к Copernicus. Execute может делать внешние запросы **только** если operator явно включил provider. В панели карты есть дата, план для выбранной сущности, список уже полученных GeoJSON-масок, переключение слоя и предупреждение о научных ограничениях. Панель не запускает скрытые массовые обработки.

## Проверка и дальнейшие шаги

Детерминированные тесты покрывают STAC normalization/ranking через mock transport, отказ при выключенном provider, NDWI 10×10, cloud/nodata, clip/геодезическую площадь, threshold, compare/zero denominator, provenance, `MISSING_GEOMETRY`, action validation, sufficiency и volume guard. В Validation V1 также проверено чтение **локального реального COG** через rasterio, выравнивание SCL, независимые reference-metrics на синтетических масках, threshold-grid, date alignment и exact KG→DWH ID bridge. Реальный CDSE вызов, точность на реальных reference masks и полноценное QGIS runtime publication **не проверены**. Нужны: проверенная граница пилотного водоёма, безопасные COG assets/доступ CDSE, количественная валидация по reference masks, оценка ошибок по сезону/облачности/разрешению и контролируемый QGIS publish workflow.

## Earth Observation Validation V1 — controlled handoff

Rasterio 1.5.1 установлен в корневую `.venv`; `backend/requirements.txt` фиксирует `rasterio>=1.4,<2`. `RasterWindow.backend` отмечает `RASTERIO` либо `TEST_FALLBACK`; live execution отклоняет второй. Настоящий CDSE вызов возможен только после `POST /api/eo/preview` с теми же entity/periods/threshold и передачи полученного `preview_id` в `POST /api/eo/execute`. Preview показывает AOI, endpoint, окна дат, максимум 2 STAC search/2 scenes, B03/B08/optional SCL и требования к доступу. Audit записывается в `data/derived_gis/network_audit/`; число HTTP range-запросов GDAL заранее неизвестно.

Проверенная геометрия может быть внесена оператором через `python -m backend.eo.geometry_cli ingest --file ... --entity-iri ... --crs ... --source-url ... --identity-basis ...`, затем после независимой проверки идентичности `python -m backend.eo.geometry_cli approve --geometry-id ... --reviewer ... --confirm-identity`. Ingest хранит raw source, нормализованный AOI, оба SHA-256 и SourceAsset-совместимый manifest в существующем parser storage; до approval состояние `PENDING_REVIEW`. Это не добавляет полигон в canonical KG и не делает bbox/Point границей водохранилища. Для Bestyubinsk используется опубликованная [ориентировочная область расположения](https://en-gb.topographic-map.com/map-4pbqtp/%D0%91%D0%B5%D1%81%D1%82%D1%8E%D0%B1%D0%B8%D0%BD%D1%81%D0%BA%D0%BE%D0%B5-%D0%B2%D0%BE%D0%B4%D0%BE%D1%85%D1%80%D0%B0%D0%BD%D0%B8%D0%BB%D0%B8%D1%89%D0%B5/) только как screen от чужого объекта, не как polygon AOI.

Cross-store pilot нашёл exact путь `Bestyubinsk Reservoir --locatedOn--> Sharyn River <--locatedOn-- hydrological station`, и в DWH доступны наблюдения `water_level`/`discharge` для точного station entity ID. Это `SAME_RIVER_ONLY`, **не** доказанный уровень водохранилища. `TemporalAlignmentRecord` различает timestamp UTC и date-only; месячный разрыв отклоняется. Корреляция возвращает `INSUFFICIENT_SAMPLE` при N<5 и `INSUFFICIENT_LINKAGE` при одной лишь связи через общую реку; даже при N≥5 возможен только `TEMPORAL_ASSOCIATION`, не causal effect.
