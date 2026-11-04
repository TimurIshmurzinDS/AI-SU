import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { satelliteApi, type EOFilePreview, type EOObservation, type EOPreview, type EOSceneSummary } from "../api/satellite";
import { mapApi, type MapFeature } from "../api/map";
import { findSatelliteEntities, satelliteEntityKind } from "./satelliteEntityPicker";
import "./SatelliteImportPanel.css";

const UX_TEXT = {
  ru: { sceneDate: "Дата спутниковой съёмки", sceneSearch: "Поиск сцены", recent: "Доступные сцены",
    allDates: "Все даты", openMap: "Открыть дату на карте", technical: "Технические метаданные",
    objects: "Найденные водные объекты", discoverMore: "Загрузить новые сцены из Copernicus",
    sceneSearchPlaceholder: "Sentinel-2 · тайл · провайдер", analysisArea: "Объект и зона анализа",
    entityPlaceholder: "Введите название реки, озера или водохранилища", changeEntity: "Изменить",
    noObjects: "Объекты по этому названию не найдены.",
    entityHelp: "Система сама подставляет внутренний идентификатор. Он доступен только в технических деталях.",
    identityReady: "Геометрия объекта подтверждена", aoiProvenance: "Зона анализа и происхождение" },
  kk: { sceneDate: "Спутниктік түсірілім күні", sceneSearch: "Көріністі іздеу", recent: "Қолжетімді көріністер",
    allDates: "Барлық күндер", openMap: "Күнді картада ашу", technical: "Техникалық метадеректер",
    objects: "Су нысанын таңдаңыз", discoverMore: "Copernicus-тен жаңа көріністерді жүктеу",
    sceneSearchPlaceholder: "Sentinel-2 · тайл · провайдер", analysisArea: "Нысан және талдау аймағы",
    entityPlaceholder: "Өзеннің, көлдің немесе су қоймасының атауын енгізіңіз", changeEntity: "Өзгерту",
    noObjects: "Бұл атау бойынша нысандар табылмады.",
    entityHelp: "Жүйе ішкі идентификаторды автоматты түрде қояды. Ол тек техникалық мәліметтерде көрсетіледі.",
    identityReady: "Нысан геометриясы расталған", aoiProvenance: "Талдау аймағы және дереккөз" },
  en: { sceneDate: "Satellite acquisition date", sceneSearch: "Search scenes", recent: "Available scenes",
    allDates: "All dates", openMap: "Open date on map", technical: "Technical metadata",
    objects: "Choose a water object", discoverMore: "Load new scenes from Copernicus",
    sceneSearchPlaceholder: "Sentinel-2 · tile · provider", analysisArea: "Object and analysis area",
    entityPlaceholder: "Enter a river, lake, or reservoir name", changeEntity: "Change",
    noObjects: "No objects match this name.",
    entityHelp: "The system fills in the internal identifier automatically. It is shown only in technical details.",
    identityReady: "Object geometry verified", aoiProvenance: "Analysis area and provenance" },
} as const;

const TEXT = {
  ru: { title: "Спутниковые данные", intro: "Импорт сцены, проверка метаданных и публикация показателей воды.",
    local: "Локальные файлы", remote: "Copernicus", choose: "Выбрать файлы", upload: "Проверить файлы",
    entity: "Водный объект", date: "Время съёмки (UTC)", green: "Зелёный канал", nir: "Ближний ИК канал",
    quality: "SCL / качество (необязательно)", band: "Канал", scale: "Масштаб", offset: "Смещение", bands: "каналов",
    confirm: "Подтверждаю соответствие каналов и радиометрию", plan: "Проверить план", run: "Запустить обработку",
    period: "Период поиска", discover: "Найти сцены", scenes: "Зарегистрированные сцены",
    results: "Опубликованные показатели", csv: "Скачать CSV", eda: "Открыть в EDA", map: "К артефакту на карте",
    metric: "Показатель", value: "Значение", acquired: "Съёмка", qualityStatus: "Качество", coverage: "Валидное покрытие",
    scientific: "Научный статус", empty: "Опубликованных наблюдений пока нет.", stage: "Этап", blocker: "Блокирующие проверки", source: "Источник",
    history: "Показать историю и аудит", current: "Только актуальные", provider: "Провайдер", collection: "Коллекция", assets: "Ресурсы" },
  kk: { title: "Спутниктік деректер", intro: "Көріністі импорттау, метадеректерді тексеру және су көрсеткіштерін жариялау.",
    local: "Жергілікті файлдар", remote: "Copernicus", choose: "Файлдарды таңдау", upload: "Файлдарды тексеру",
    entity: "Канондық нысан", date: "Түсірілім уақыты (UTC)", green: "Жасыл арна", nir: "Жақын ИҚ арна",
    quality: "SCL / сапа (міндетті емес)", band: "Арна", scale: "Масштаб", offset: "Ығысу", bands: "арна",
    confirm: "Арналар сәйкестігі мен радиометрияны растаймын", plan: "Жоспарды тексеру", run: "Өңдеуді бастау",
    period: "Іздеу кезеңі", discover: "Көріністерді табу", scenes: "Тіркелген көріністер",
    results: "Жарияланған көрсеткіштер", csv: "CSV жүктеу", eda: "EDA-да ашу", map: "Картадағы артефакт",
    metric: "Көрсеткіш", value: "Мән", acquired: "Түсірілім", qualityStatus: "Сапа", coverage: "Жарамды қамту",
    scientific: "Ғылыми мәртебе", empty: "Жарияланған бақылаулар әлі жоқ.", stage: "Кезең", blocker: "Бұғаттайтын тексерулер", source: "Дереккөз",
    history: "Тарих пен аудитті көрсету", current: "Тек өзекті", provider: "Провайдер", collection: "Жинақ", assets: "Ресурстар" },
  en: { title: "Satellite data", intro: "Import a scene, verify metadata, and publish water metrics.",
    local: "Local files", remote: "Copernicus", choose: "Choose files", upload: "Inspect files",
    entity: "Canonical entity", date: "Acquisition time (UTC)", green: "Green band", nir: "Near-infrared band",
    quality: "SCL / quality (optional)", band: "Band", scale: "Scale", offset: "Offset", bands: "bands",
    confirm: "I confirm the mapping and radiometry", plan: "Validate plan", run: "Start processing",
    period: "Search period", discover: "Find scenes", scenes: "Registered scenes",
    results: "Published metrics", csv: "Download CSV", eda: "Open in EDA", map: "Open artifact on map",
    metric: "Metric", value: "Value", acquired: "Acquired", qualityStatus: "Quality", coverage: "Valid coverage",
    scientific: "Scientific status", empty: "No published observations yet.", stage: "Stage", blocker: "Blocking checks", source: "Source",
    history: "Show history and audit", current: "Current only", provider: "Provider", collection: "Collection", assets: "Assets" },
} as const;

type BandForm = { asset_id: string; band: number; scale: number; offset: number; radiometry_confirmed: boolean };
const initialBand = (): BandForm => ({ asset_id: "", band: 1, scale: 1, offset: 0, radiometry_confirmed: false });

export default function SatelliteImportPanel() {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage === "kk" ? "kk" : i18n.resolvedLanguage === "en" ? "en" : "ru";
  const tx = TEXT[language];
  const ux = UX_TEXT[language];
  const locale = language === "en" ? "en-US" : language === "kk" ? "kk-KZ" : "ru-RU";
  const [mode, setMode] = useState<"local" | "remote">("remote");
  const [files, setFiles] = useState<File[]>([]);
  const [preview, setPreview] = useState<EOPreview | null>(null);
  const [entity, setEntity] = useState("");
  const [entitySearch, setEntitySearch] = useState("");
  const [acquired, setAcquired] = useState("");
  const [green, setGreen] = useState<BandForm>(initialBand);
  const [nir, setNir] = useState<BandForm>(initialBand);
  const [quality, setQuality] = useState<BandForm>(initialBand);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [scenes, setScenes] = useState<EOSceneSummary[]>([]);
  const [sceneId, setSceneId] = useState("");
  const [sceneDate, setSceneDate] = useState("");
  const [sceneSearch, setSceneSearch] = useState("");
  const [entityCandidates, setEntityCandidates] = useState<MapFeature[]>([]);
  const [plan, setPlan] = useState<any>(null);
  const [job, setJob] = useState<any>(null);
  const [rows, setRows] = useState<EOObservation[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const payload = useMemo(() => ({
    preview_id: mode === "local" ? preview?.preview_id ?? null : null,
    scene_id: mode === "remote" ? sceneId || null : null,
    entity_iri: entity, acquisition_datetime: acquired || null, threshold: 0,
    band_mapping: mode === "local" ? {
      green, nir, ...(quality.asset_id ? { quality: { ...quality, radiometry_confirmed: true } } : {}),
    } : {},
  }), [mode, preview, sceneId, entity, acquired, green, nir, quality]);

  const selectedScene = useMemo(
    () => scenes.find((scene) => scene.scene_id === sceneId) ?? null,
    [scenes, sceneId],
  );
  const visibleScenes = useMemo(() => scenes
    .filter((scene) => !sceneDate || scene.acquisition_datetime.slice(0, 10) === sceneDate)
    .filter((scene) => {
      const query = sceneSearch.trim().toLocaleLowerCase();
      if (!query) return true;
      return `${scene.scene_id} ${scene.collection} ${scene.provider}`.toLocaleLowerCase().includes(query);
    })
    .sort((left, right) => Date.parse(right.acquisition_datetime) - Date.parse(left.acquisition_datetime))
    .slice(0, 12), [sceneDate, sceneSearch, scenes]);
  const visibleEntities = useMemo(
    () => findSatelliteEntities(entityCandidates, entitySearch, 10),
    [entityCandidates, entitySearch],
  );
  const selectedEntity = useMemo(
    () => entityCandidates.find((candidate) => candidate.iri === entity) ?? null,
    [entity, entityCandidates],
  );

  useEffect(() => {
    const controller = new AbortController();
    mapApi.features(7_000, controller.signal)
      .then((response) => {
        const candidates = (response.data?.features ?? []).filter(
          (feature: MapFeature) => Boolean(feature.iri),
        );
        setEntityCandidates(candidates);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  async function loadRows(includeHistory = showHistory) {
    const result = await satelliteApi.observations(includeHistory ? "include_history=true" : "");
    setRows(result.items);
  }
  useEffect(() => {
    let active = true;
    satelliteApi.observations(showHistory ? "include_history=true" : "")
      .then((result) => { if (active) setRows(result.items); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : String(cause)); });
    return () => { active = false; };
  }, [showHistory]);
  useEffect(() => {
    if (mode !== "remote") return;
    let active = true;
    satelliteApi.scenes()
      .then((result) => {
        if (!active) return;
        setScenes(result.items);
        const first = result.items
          .slice()
          .sort((left, right) => Date.parse(right.acquisition_datetime) - Date.parse(left.acquisition_datetime))[0];
        setSceneId((current) => current || first?.scene_id || "");
        setSceneDate((current) => current || first?.acquisition_datetime.slice(0, 10) || "");
      })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : String(cause)); });
    return () => { active = false; };
  }, [mode]);
  useEffect(() => {
    if (!job?.id || ["ready", "failed"].includes(job.status)) return;
    const timer = window.setInterval(async () => {
      try {
        const next = await satelliteApi.job(job.id);
        setJob(next);
        if (next.status === "ready") { window.clearInterval(timer); await loadRows(showHistory); window.dispatchEvent(new Event("ai-energy:data-refresh")); }
        if (next.status === "failed") window.clearInterval(timer);
      } catch (cause) {
        window.clearInterval(timer);
        setError(cause instanceof Error ? cause.message : String(cause));
      }
    }, 1200);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status, showHistory]);

  async function act(action: () => Promise<any>, done: (value: any) => void) {
    setBusy(true); setError("");
    try { done(await action()); } catch (cause) { setError(cause instanceof Error ? cause.message : String(cause)); }
    finally { setBusy(false); }
  }
  const updateBand = (setter: (value: BandForm) => void, value: BandForm, key: keyof BandForm, next: string | boolean) =>
    setter({ ...value, [key]: typeof next === "boolean" || key === "asset_id" ? next : Number(next) } as BandForm);
  const bandEditor = (label: string, value: BandForm, setter: (value: BandForm) => void, required = true) => <fieldset>
    <legend>{label}</legend>
    <select value={value.asset_id} onChange={(event) => updateBand(setter, value, "asset_id", event.target.value)}>
      <option value="">—</option>{preview?.files.filter((file) => file.raster).map((file) => <option key={file.asset_id} value={file.asset_id}>{file.original_filename}</option>)}
    </select>
    <label>{tx.band}<input type="number" min="1" value={value.band} onChange={(event) => updateBand(setter, value, "band", event.target.value)} /></label>
    <label>{tx.scale}<input type="number" step="any" value={value.scale} onChange={(event) => updateBand(setter, value, "scale", event.target.value)} /></label>
    <label>{tx.offset}<input type="number" step="any" value={value.offset} onChange={(event) => updateBand(setter, value, "offset", event.target.value)} /></label>
    {required && <label className="eo-confirm"><input type="checkbox" checked={value.radiometry_confirmed} onChange={(event) => updateBand(setter, value, "radiometry_confirmed", event.target.checked)} />{tx.confirm}</label>}
  </fieldset>;

  return <section className="eo-import">
    <header><div><span>EO / WATER</span><h2>{tx.title}</h2><p>{tx.intro}</p></div><div className="eo-mode"><button className={mode === "local" ? "active" : ""} onClick={() => setMode("local")}>{tx.local}</button><button className={mode === "remote" ? "active" : ""} onClick={() => setMode("remote")}>{tx.remote}</button></div></header>
    {error && <div className="eo-alert" role="alert">{error}</div>}
    <div className="eo-form-grid">
      <div className="eo-card">
        <strong>01 · {tx.source}</strong>
        {mode === "local" ? <>
          <label className="eo-drop">{tx.choose}<input type="file" multiple accept=".tif,.tiff,.jp2,.json" onChange={(event) => setFiles(Array.from(event.target.files || []))} /><small>{files.map((file) => file.name).join(" · ")}</small></label>
          <button disabled={busy || !files.length} onClick={() => void act(() => satelliteApi.upload(files), (value) => { setPreview(value); const raster = value.files.find((file: EOFilePreview) => file.raster); if (raster) { setGreen({ ...initialBand(), asset_id: raster.asset_id }); setNir({ ...initialBand(), asset_id: raster.asset_id, band: Math.min(2, raster.raster?.band_count || 1) }); } })}>{tx.upload}</button>
          {preview && <div className="eo-preview"><code>{preview.preview_id}</code>{preview.files.map((file) => <div key={file.asset_id}><strong>{file.original_filename}</strong><span>{file.raster ? `${file.raster.width}×${file.raster.height} · ${file.raster.band_count} ${tx.bands} · ${file.raster.crs || "CRS?"}` : file.stac?.scene_id}</span></div>)}</div>}
        </> : <>
          <div className="eo-scene-filters">
            <label>{ux.sceneDate}<input type="date" value={sceneDate} onChange={(event) => {
              const nextDate = event.target.value;
              setSceneDate(nextDate);
              const first = scenes.find((scene) => !nextDate || scene.acquisition_datetime.startsWith(nextDate));
              setSceneId(first?.scene_id ?? "");
            }} /></label>
            <label>{ux.sceneSearch}<input type="search" value={sceneSearch} onChange={(event) => setSceneSearch(event.target.value)} placeholder={ux.sceneSearchPlaceholder} /></label>
            <button type="button" onClick={() => setSceneDate("")}>{ux.allDates}</button>
          </div>
          <div className="eo-scene-browser" data-testid="eo-scene-browser" aria-label={ux.recent}>
            {visibleScenes.map((scene) => <button
              type="button"
              key={scene.scene_id}
              className={scene.scene_id === sceneId ? "active" : ""}
              aria-pressed={scene.scene_id === sceneId}
              onClick={() => setSceneId(scene.scene_id)}
            >
              <span><strong>{new Date(scene.acquisition_datetime).toLocaleDateString(locale)}</strong><small>{scene.collection}</small></span>
              <span><b>{scene.cloud_cover == null ? "—" : `${scene.cloud_cover.toFixed(0)}%`}</b><small>{scene.scene_id.split("_").at(-2) ?? scene.scene_id.slice(-14)}</small></span>
            </button>)}
            {!visibleScenes.length && <p>{tx.empty}</p>}
          </div>
          {selectedScene && <div className="eo-scene-details" data-testid="eo-scene-details">
            <div><span>{new Date(selectedScene.acquisition_datetime).toLocaleString(locale)}</span><Link to={`/map?workspace=satellite&satellite_date=${selectedScene.acquisition_datetime.slice(0, 10)}`}>{ux.openMap}</Link></div>
            <details><summary>{ux.technical}</summary><code>{selectedScene.scene_id}</code><span>{tx.provider}: {selectedScene.provider} · {tx.collection}: {selectedScene.collection}</span><span>{tx.assets}: {selectedScene.asset_keys.join(", ")}</span></details>
          </div>}
          <details className="eo-discover-more"><summary>{ux.discoverMore}</summary>
            <label>{tx.period}<div className="eo-inline"><input type="date" value={start} onChange={(event) => setStart(event.target.value)} /><input type="date" value={end} onChange={(event) => setEnd(event.target.value)} /></div></label>
            <button disabled={busy || !entity || !start || !end} onClick={() => void act(() => satelliteApi.discover({ entity_iri: entity, start, end, limit: 12 }), (value) => { setScenes(value.scenes); setSceneId(value.scenes[0]?.scene_id || ""); setSceneDate(value.scenes[0]?.acquisition_datetime?.slice(0, 10) || ""); })}>{tx.discover}</button>
          </details>
        </>}
      </div>
      <div className="eo-card"><strong>02 · {ux.analysisArea}</strong>
        <div className="eo-entity-picker">
          <label>{tx.entity}<input
            type="search"
            value={entitySearch}
            onChange={(event) => setEntitySearch(event.target.value)}
            placeholder={ux.entityPlaceholder}
            autoComplete="off"
          /></label>
          {selectedEntity && <div className="eo-selected-entity" data-testid="eo-selected-entity">
            <div><strong>{selectedEntity.label}</strong><span>{satelliteEntityKind(selectedEntity, language)} · {ux.identityReady}</span></div>
            <button type="button" onClick={() => { setEntity(""); setEntitySearch(""); }}>{ux.changeEntity}</button>
          </div>}
          {!selectedEntity && <div className="eo-entity-options" aria-label={ux.objects}>
            {visibleEntities.map((candidate) => <button
              type="button"
              key={candidate.id}
              onClick={() => { setEntity(candidate.iri ?? ""); setEntitySearch(candidate.label); }}
            >
              <strong>{candidate.label}</strong>
              <span>{satelliteEntityKind(candidate, language)} · {ux.identityReady}</span>
            </button>)}
            {!visibleEntities.length && <p>{ux.noObjects}</p>}
          </div>}
          <small className="eo-entity-help">{ux.entityHelp}</small>
        </div>
        {mode === "local" && <><label>{tx.date}<input type="datetime-local" value={acquired} onChange={(event) => setAcquired(event.target.value)} /></label><div className="eo-bands">{bandEditor(tx.green, green, setGreen)}{bandEditor(tx.nir, nir, setNir)}{bandEditor(tx.quality, quality, setQuality, false)}</div></>}
        <div className="eo-actions"><button disabled={busy || (!preview && !sceneId) || !entity} onClick={() => void act(() => satelliteApi.plan(payload), setPlan)}>{tx.plan}</button><button className="primary" disabled={busy || plan?.state !== "READY"} onClick={() => void act(() => satelliteApi.start(payload), setJob)}>{tx.run}</button></div>
        {plan && <div className={`eo-plan ${plan.state.toLowerCase()}`}><strong>{plan.state}</strong><span>{tx.blocker}: {(plan.blockers || []).join(", ") || "—"}</span><span>AOI {plan.aoi.spatial_id} · {plan.aoi.area_km2.toFixed(2)} km²</span><span>{plan.profile.method} · {plan.profile.version} · threshold {plan.profile.threshold}</span></div>}
        {job && <div className="eo-job"><strong>{job.status}</strong><span>{tx.stage}: {job.metadata?.stage || "queued"} · {job.metadata?.progress_percent || 0}%</span>{job.error && <code>{job.error}</code>}</div>}
      </div>
    </div>
    <div className="eo-results"><div className="eo-results-head"><div><span>03 · DWH · {showHistory ? tx.history : tx.current}</span><h3>{tx.results}</h3></div><div><label className="eo-history-toggle"><input type="checkbox" checked={showHistory} onChange={(event) => setShowHistory(event.target.checked)} />{tx.history}</label><button onClick={() => void satelliteApi.downloadCsv()}>{tx.csv}</button><Link to="/analytics?dataset=vw_eo_water_observations&metric=water_area_valid_aoi_km2">{tx.eda}</Link></div></div>
      {rows.length ? <div className="eo-table-wrap"><table><thead><tr><th>{tx.acquired}</th><th>{tx.metric}</th><th>{tx.value}</th><th>{tx.coverage}</th><th>{tx.qualityStatus}</th><th>{tx.scientific}</th><th>{ux.aoiProvenance}</th></tr></thead><tbody>{rows.map((row) => <tr key={row.observation_id}><td>{new Date(row.acquisition_datetime).toLocaleString(locale)}</td><td><strong>{row.metric}</strong><small>{row.scene_id}</small></td><td>{row.value === null ? "NULL" : `${new Intl.NumberFormat(locale, { maximumFractionDigits: 6 }).format(row.value)} ${row.unit}`}</td><td>{row.valid_coverage_fraction === null ? "—" : `${(row.valid_coverage_fraction * 100).toFixed(1)}%`}</td><td>{row.quality_status}</td><td><strong>{row.scientific_validation_status}</strong><small>{row.method_version}</small></td><td><code>{row.measurement_scope}</code>{row.derived_artifact_id && <Link to={`/map?eo_artifact=${encodeURIComponent(row.derived_artifact_id)}`}>{tx.map}</Link>}</td></tr>)}</tbody></table></div> : <p className="eo-empty">{tx.empty}</p>}
    </div>
  </section>;
}
