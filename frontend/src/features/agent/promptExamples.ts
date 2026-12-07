export interface AgentPromptExample {
  id: string;
  title: string;
  prompt: string;
}

type SupportedLanguage = "ru" | "kk" | "en";

const PROMPT_EXAMPLES: Record<SupportedLanguage, readonly AgentPromptExample[]> = {
  ru: [
    {
      id: "weather_ml_forecast",
      title: "ML-прогноз погоды и рисков (v4.0)",
      prompt: "Покажи прогноз ансамбля ML-моделей AI-SU Hybrid Weather Fusion v4.0 на +24/+48/+72 ч для Алматы, Астаны и Балхаш-Алакольского бассейна (температура, осадки, фаза, ветер, калиброванные риски заморозков и морозов) и влияние на 72-часовую выработку ГЭС. Явно отдели ML-прогноз от фактических наблюдений Казгидромета и укажи погрешность ±MAE и ±1σ.",
    },
    {
      id: "hydropower_potential",
      title: "Гидропотенциал, LCOE и прогноз ГЭС",
      prompt: "Рассчитай 4-уровневый гидроэнергетический потенциал Или-Балхашского бассейна (теоретический, технический, экономический LCOE и экологический устойчивый), гарантированную мощность P90, верификацию по фактической выработке ГЭС, потенциал речной сети HydroRIVERS и живой 72-часовой прогноз мощности по Hybrid Weather Fusion v4.0.",
    },
    {
      id: "balkhash_surface",
      title: "Площадь Балхаша за 3 года",
      prompt: "Проанализируй динамику площади водной поверхности озера Балхаш за последние три полных года. Сравни одинаковые месяцы, покажи начальное и конечное значение, абсолютное и процентное изменение, минимумы, максимумы, покрытие снимками и ограничения метода. Добавь таблицу, линейный график и карту использованных спутниковых сцен; не делай вывод о причинах без подтверждающих данных.",
    },
    {
      id: "ili_delta",
      title: "Иле и дельта",
      prompt: "Подготовь глубокий анализ реки Иле в пределах Казахстана и её дельты за последние три года: динамика открытой воды, доступные гидропосты, расход и уровень воды, сезонные отклонения и связь с площадью Балхаша. Дай карту объектов, временной график, сравнительную таблицу по годам и список источников; статистическую связь не называй причинностью.",
    },
    {
      id: "hydropost_statistics",
      title: "Статистика гидропостов",
      prompt: "Сравни доступные гидропосты бассейна Балхаш — Алаколь за выбранный период. Для каждого поста покажи число наблюдений, полноту временного ряда, минимум, максимум, среднее, медиану и изменение относительно предыдущего сопоставимого периода. Построй таблицу и графики, отметь пропуски и не смешивай расход, уровень воды и изменение уровня.",
    },
    {
      id: "monthly_surface_table",
      title: "Таблица и график площади",
      prompt: "Построй таблицу и линейный график площади водной поверхности Балхаша по месяцам. Для каждой точки укажи число спутниковых сцен, валидное покрытие, облачность, метод и научный статус результата. Приложи карту покрытия и явно отдели отсутствующие измерения от нулевых значений.",
    },
    {
      id: "water_balance",
      title: "Данные для водного баланса",
      prompt: "Каких данных не хватает для полного водного баланса бассейна Балхаш — Алаколь? Отдельно перечисли доступные измерения и отсутствующие компоненты: приток, осадки, испарение, водозабор, сбросы и изменение запасов. Не выдавай отсутствие данных за нулевое значение, укажи источники и предложи конкретный план закрытия пробелов.",
    },
  ],
  kk: [
    {
      id: "weather_ml_forecast",
      title: "ML ауа райы және қауіптер болжамы (v4.0)",
      prompt: "AI-SU Hybrid Weather Fusion v4.0 ML-модельдер ансамблінің Алматы, Астана және Балқаш-Алакөл бассейні бойынша +24/+48/+72 сағ болжамын (температура, жауын-шашын, фаза, жел, үсік және аяз қаупі) және СЭС өндірісіне әсерін көрсет. ML-болжамды Қазгидрометтің нақты бақылауларынан бөлек белгілеп, ±MAE және ±1σ дәлдігін көрсет.",
    },
    {
      id: "hydropower_potential",
      title: "СЭС гидроәлеуеті, LCOE және болжам",
      prompt: "Іле-Балқаш бассейнінің 4 деңгейлі су энергетикалық әлеуетін (теориялық, техникалық, экономикалық LCOE және экологиялық тұрақты), кепілдендірілген P90 қуатын, СЭС нақты өндірісі бойынша верификацияны, HydroRIVERS өзен желісінің әлеуетін және Hybrid Weather Fusion v4.0 бойынша 72 сағаттық қуат болжамын есепте.",
    },
    {
      id: "balkhash_surface",
      title: "Балқаш ауданының 3 жылдық серпіні",
      prompt: "Балқаш көлінің су беті ауданының соңғы үш толық жылдағы өзгерісін талда. Бірдей айларды салыстыр, бастапқы және соңғы мәнді, абсолюттік және пайыздық өзгерісті, минимумды, максимумды, көріністермен қамтуды және әдіс шектеулерін көрсет. Кестені, сызықтық графикті және пайдаланылған спутниктік көріністер картасын тірке; дәлелсіз себептік қорытынды жасама.",
    },
    {
      id: "ili_delta",
      title: "Іле және атырау",
      prompt: "Қазақстан аумағындағы Іле өзені мен оның атырауы бойынша соңғы үш жылға терең талдау жаса: ашық су ауданының серпіні, қолжетімді гидробекеттер, су шығыны мен деңгейі, маусымдық ауытқулар және Балқаш ауданына статистикалық байланысы. Нысандар картасын, уақыттық графикті, жылдар бойынша салыстырмалы кестені және дереккөздерді бер; байланысты себептілік деп көрсетпе.",
    },
    {
      id: "hydropost_statistics",
      title: "Гидробекеттер статистикасы",
      prompt: "Балқаш — Алакөл бассейніндегі қолжетімді гидробекеттерді таңдалған кезең үшін салыстыр. Әр бекет бойынша бақылаулар санын, уақыт қатарының толықтығын, минимумды, максимумды, орташа мен медиананы және алдыңғы салыстырмалы кезеңге өзгерісті көрсет. Кесте мен графиктер құр, олқылықтарды белгіле және су шығынын, су деңгейін әрі деңгей өзгерісін араластырма.",
    },
    {
      id: "monthly_surface_table",
      title: "Аудан кестесі мен графигі",
      prompt: "Балқаштың су беті ауданын айлар бойынша кесте және сызықтық график түрінде көрсет. Әр нүкте үшін спутниктік көріністер санын, жарамды қамтуды, бұлттылықты, әдісті және нәтиженің ғылыми мәртебесін көрсет. Қамту картасын тірке және жоқ өлшемдерді нөлдік мәндерден анық ажырат.",
    },
    {
      id: "water_balance",
      title: "Су балансына қажетті деректер",
      prompt: "Балқаш — Алакөл бассейнінің толық су балансы үшін қандай деректер жетіспейді? Қолжетімді өлшемдер мен жоқ құрамдарды бөлек көрсет: ағын, жауын-шашын, булану, су алу, су жіберу және қор өзгерісі. Деректің жоқтығын нөл деп көрсетпе, дереккөздерді ата және олқылықтарды жабудың нақты жоспарын ұсын.",
    },
  ],
  en: [
    {
      id: "weather_ml_forecast",
      title: "ML weather & hazard forecast (v4.0)",
      prompt: "Show the AI-SU Hybrid Weather Fusion v4.0 ML ensemble forecast (+24/+48/+72h) for Almaty, Astana, and the Balkhash–Alakol basin (temperature, precipitation, phase, wind, calibrated frost/freeze hazard probabilities) and its 72-hour impact on HPP generation. Explicitly distinguish ML model forecasts from official Kazhydromet observations and state ±MAE and ±1σ uncertainty.",
    },
    {
      id: "hydropower_potential",
      title: "Hydropower potential, LCOE & 72h forecast",
      prompt: "Calculate the 4-tier hydropower potential of the Ili-Balkhash basin (theoretical, technical, economic LCOE, and ecological sustainable), firm power P90, historical generation validation, HydroRIVERS river-network Tree-DP potential, and the live 72-hour weather-driven power forecast from Hybrid Weather Fusion v4.0.",
    },
    {
      id: "balkhash_surface",
      title: "Three-year Balkhash area trend",
      prompt: "Analyse the surface-water area of Lake Balkhash over the last three complete years. Compare the same months and report the start and end values, absolute and percentage change, minima, maxima, scene coverage, and method limitations. Attach a table, line chart, and map of the satellite scenes used, and do not claim causes without supporting evidence.",
    },
    {
      id: "ili_delta",
      title: "Ili River and delta",
      prompt: "Prepare an in-depth three-year analysis of the Ili River within Kazakhstan and its delta: open-water dynamics, available gauges, discharge and water level, seasonal deviations, and the statistical relationship with Lake Balkhash area. Provide an object map, time chart, annual comparison table, and sources; do not present association as causation.",
    },
    {
      id: "hydropost_statistics",
      title: "Gauge statistics",
      prompt: "Compare the available hydrological gauges in the Balkhash–Alakol basin for the selected period. For each gauge show observation count, time-series completeness, minimum, maximum, mean, median, and change from the previous comparable period. Build a table and charts, flag missing data, and never mix discharge, water level, and level change.",
    },
    {
      id: "monthly_surface_table",
      title: "Monthly area table and chart",
      prompt: "Build a monthly table and line chart of Lake Balkhash surface-water area. For every point report the number of satellite scenes, valid coverage, cloud cover, method, and scientific status. Attach a coverage map and clearly distinguish missing measurements from genuine zero values.",
    },
    {
      id: "water_balance",
      title: "Data needed for water balance",
      prompt: "Which data are missing for a complete water balance of the Balkhash–Alakol basin? List available measurements and missing components separately: inflow, precipitation, evaporation, withdrawals, releases, and storage change. Never treat missing data as zero; cite the available sources and propose a concrete plan to close each gap.",
    },
  ],
};

const EXAMPLE_LABELS: Record<SupportedLanguage, string> = {
  ru: "Примеры аналитических запросов",
  kk: "Аналитикалық сұрау үлгілері",
  en: "Analysis prompt examples",
};

function normalizeLanguage(language: string): SupportedLanguage {
  const normalized = language.trim().toLowerCase();
  if (normalized.startsWith("kk") || normalized.startsWith("kz")) {
    return "kk";
  }
  if (normalized.startsWith("en")) {
    return "en";
  }
  return "ru";
}

export function getAgentPromptExamples(language: string): AgentPromptExample[] {
  return PROMPT_EXAMPLES[normalizeLanguage(language)].map((item) => ({ ...item }));
}

export function getAgentPromptExamplesLabel(language: string): string {
  return EXAMPLE_LABELS[normalizeLanguage(language)];
}
