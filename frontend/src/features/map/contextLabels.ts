const classes: Record<string, string> = {10:"Деревья",20:"Кустарники",30:"Травянистая растительность",40:"Сельхозугодья",50:"Застройка",60:"Оголённые и редкие растительные покровы",70:"Снег и лёд",80:"Постоянные водоёмы",90:"Травянистые водно-болотные угодья",95:"Мангровые леса",100:"Мхи и лишайники"};
const labels: Record<string,string> = {
  gdo_spi1_area_weighted_mean:"Средний индекс засухи SPI‑1",gdo_spi1_valid_fraction:"Доля площади с данными SPI‑1",
  gfm_source_footprint_fraction:"Доля площади в охвате GFM",gfm_evaluable_fraction:"Доля площади с пригодными данными GFM",
  gfm_flood_any_area_km2_sampled:"Площадь обнаруженного затопления за период (выборка)",
  gfm_flood_fraction_of_evaluable:"Доля затопления среди пригодных пикселей",
  gfm_advisory_flagged_fraction:"Доля площади с предупреждениями GFM",
  gfm_native_sample_flood_fraction:"Доля затопления в выборке GFM 20 м",gfm_native_valid_area_fraction:"Доля площади зоны в выборке GFM 20 м",
  esri_valid_fraction:"Доля площади с данными Esri",
  nasadem_mean_elevation_m:"Средняя высота NASADEM",nasadem_min_elevation_m:"Минимальная высота NASADEM",nasadem_max_elevation_m:"Максимальная высота NASADEM",nasadem_valid_fraction:"Доля площади с данными NASADEM",
  modis_et_mm_year:"Годовая эвапотранспирация MODIS",modis_pet_mm_year:"Годовая потенциальная эвапотранспирация MODIS",modis_valid_fraction:"Доля площади с данными MODIS",modis_qc_mean_percent:"Средний показатель качества MODIS",
  modis_et_mm_source_period:"Эвапотранспирация MODIS за период источника",modis_pet_mm_source_period:"Потенциальная эвапотранспирация MODIS за период источника",
  modis_interpolated_input_days_percent:"Доля дней с интерполированными входными LAI/FPAR",
  modis_snow_observed_fraction_mean:"Средняя наблюдаемая доля снежного покрова",modis_snow_valid_fraction_mean:"Средняя доля площади с данными о снеге",
  mndwi_mean:"Средний водный индекс MNDWI",mndwi_valid_fraction:"Доля площади с валидным MNDWI",
  native_valid_sample_mndwi:"MNDWI выборки Landsat 30 м",native_valid_area_fraction:"Доля площади с пригодными пикселями Landsat 30 м",
  dem_valid_fraction:"Доля площади с данными высот", dem_mean_elevation_m:"Средняя высота",
  dem_min_elevation_m:"Минимальная высота", dem_max_elevation_m:"Максимальная высота",
  landcover_valid_fraction:"Доля площади с данными земного покрова", rgb_available_fraction:"Доля площади со спутниковым изображением",
  overture_place_count:"Места и организации Overture", intersecting_building_footprints:"Контуры зданий, пересекающие участок",
};
export function contextLabel(row: Record<string,unknown>): string {
  const metric=String(row.metric ?? "");
  const esri=/^esri_class_(\d+)_area_km2_sampled$/.exec(metric);
  const esriClasses:Record<string,string>={1:"водоёмы",2:"деревья",4:"затопленная растительность",5:"сельхозугодья",7:"застройка",8:"оголённая поверхность",9:"снег и лёд",10:"облака",11:"пастбища и природная низкая растительность"};
  if(esri && esriClasses[esri[1]]) return `Площадь Esri: ${esriClasses[esri[1]]}`;
  const match=/^lc_(\d+)_(?:sample_)?km2$/.exec(metric);
  if(match && classes[match[1]]) return `Площадь: ${classes[match[1]].toLowerCase()}`;
  const label=labels[metric] ?? metric;
  if(metric!=="intersecting_building_footprints") return label;
  const source=String(row.source_url ?? "");
  const provider=/microsoft/i.test(source)?"Microsoft":/GBA|zhu-xlab/i.test(source)?"Global Building Atlas":"источник не определён";
  return `${label} · ${provider}`;
}
export function contextValue(row: Record<string,unknown>): string {
  if(typeof row.value_numeric!=="number" || !Number.isFinite(row.value_numeric)) return "—";
  const fraction=row.unit==="fraction";
  const unit:Record<string,string>={fraction:"%",percent:"%","%":"%",m:"м",mm:"мм",mm_year:"мм/год","mm/year":"мм/год","mm/source_period":"мм за период источника",km2:"км²",km2_sampled:"км² (оценка по сетке)",km2_sampled_300m:"км² (сетка 300 м)",source_records:"записей источника",index:"(безразмерный)",dimensionless:"(безразмерный)"};
  return `${new Intl.NumberFormat("ru-RU",{maximumFractionDigits: row.unit==="source_records"?0:2}).format(row.value_numeric*(fraction?100:1))} ${unit[String(row.unit)] ?? String(row.unit ?? "")}`;
}

export function contextSourcePeriod(row:Record<string,unknown>): string {
  const metadata=(row.metadata && typeof row.metadata==="object" ? row.metadata : {}) as Record<string,unknown>;
  const start=typeof metadata.period_start==="string"?metadata.period_start:"";
  const end=typeof metadata.period_end==="string"?metadata.period_end:"";
  const year=start.slice(0,4);
  const format=(value:string)=>/^\d{4}-\d{2}-\d{2}$/.test(value)?value.split("-").reverse().join("."):value;
  const period=start===`${year}-01-01` && end===`${year}-12-31`?`${year} год`:[format(start),format(end)].filter(Boolean).join(" — ");
  return [typeof metadata.dataset_label==="string"?metadata.dataset_label:"",period].filter(Boolean).join(" · ");
}
