import type { UiLang } from "./formatters";

export interface StationDisplayInput {
  station_id?: string | null;
  station_name?: string | null;
  region_ru?: string | null;
  wmo_id?: string | null;
  in_balkhash_alakol_basin?: boolean | null;
}

export interface NormalizedStationDisplay {
  name: string;
  region: string;
  subtitle: string;
}

interface StationCanonicalEntry {
  ru: string;
  kk?: string;
  en: string;
  noteRu?: string;
  noteEn?: string;
}

const STATION_BY_ID: Record<string, StationCanonicalEntry> = {
  // Kazhydromet basin stations with typos / homoglyphs / duplicates
  "4307920": { ru: "Кеген", en: "Kegen" },
  "4327690": { ru: "Алматы", en: "Almaty" },
  "4327700": { ru: "Алматы (Каменское плато)", en: "Almaty (Kamenskoye Plato)" },
  "4687510": { ru: "Балхаш", kk: "Балқаш", en: "Balkhash" },
  "4697960": { ru: "Актогай", kk: "Ақтоғай", en: "Aktogay", noteRu: "Абайская обл. · 4697960", noteEn: "Abai Region · 4697960" },
  "4827510": { ru: "Актогай", kk: "Ақтоғай", en: "Aktogay", noteRu: "Карагандинская обл. · 4827510", noteEn: "Karaganda Region · 4827510" },
  "4827870": { ru: "Баршатас", en: "Barshatas", noteRu: "Казгидромет · 4827870", noteEn: "Kazhydromet · 4827870" },

  // Meteostat / WMO stations across Kazakhstan
  "MS_28676": { ru: "Петропавловск (Бишкуль)", en: "Petropavl (Bishkul)" },
  "MS_28679": { ru: "Петропавловск", kk: "Петропавл", en: "Petropavl" },
  "MS_28766": { ru: "Благовещенка", en: "Blagoveshchenka" },
  "MS_28867": { ru: "Сарыколь", kk: "Сарыкөл", en: "Sarykol" },
  "MS_28873": { ru: "Тайынша", en: "Taiynsha" },
  "MS_28879": { ru: "Кокшетау", kk: "Көкшетау", en: "Kokshetau" },
  "MS_28952": { ru: "Костанай", kk: "Қостанай", en: "Kostanay" },
  "MS_28966": { ru: "Рузаевка", en: "Ruzaevka" },
  "MS_28978": { ru: "Балкашино", en: "Balkashino" },
  "MS_28984": { ru: "Щучинск", en: "Shchuchinsk" },
  "MS_28993": { ru: "Голубовка", en: "Golubovka" },
  "MS_29802": { ru: "Михайловка", en: "Mikhailovka" },
  "MS_29807": { ru: "Иртышск", kk: "Ертіс", en: "Irtyshsk" },
  "MS_34398": { ru: "Жалпактал", kk: "Жалпақтал", en: "Zhalpaktal" },
  "MS_34691": { ru: "Новый Уштоган", en: "Novy Ushtogan" },
  "MS_34798": { ru: "Курмангазы", kk: "Құрманғазы", en: "Kurmangazy" },
  "MS_35078": { ru: "Атбасар", en: "Atbasar" },
  "MS_35085": { ru: "Акколь", kk: "Ақкөл", en: "Akkol" },
  "MS_35106": { ru: "Рубежинское", en: "Rubezhinskoye" },
  "MS_35108": { ru: "Уральск", kk: "Орал", en: "Oral (Uralsk)" },
  "MS_35118": { ru: "Шынгырлау", kk: "Шыңғырлау", en: "Shyngyrlau" },
  "MS_35173": { ru: "Жалтыр", en: "Zhaltyr" },
  "MS_35188": { ru: "Астана", en: "Astana" },
  "MS_35217": { ru: "Жымпиты", en: "Zhympity" },
  "MS_35229": { ru: "Актобе", kk: "Ақтөбе", en: "Aktobe" },
  "MS_35302": { ru: "Чапаево", en: "Chapaev" },
  "MS_35344": { ru: "Карабутак", kk: "Қарабұтақ", en: "Karabutak" },
  "MS_35357": { ru: "Баршын", en: "Barshyn" },
  "MS_35358": { ru: "Торгай", kk: "Торғай", en: "Torgay" },
  "MS_35394": { ru: "Караганда", kk: "Қарағанды", en: "Karaganda" },
  "MS_35406": { ru: "Тайпак", kk: "Тайпақ", en: "Taipak" },
  "MS_35416": { ru: "Уил", kk: "Ойыл", en: "Uil" },
  "MS_35426": { ru: "Темир", kk: "Темір", en: "Temir" },
  "MS_35437": { ru: "Эмба", kk: "Ембі", en: "Emba" },
  "MS_35449": { ru: "Нура (Карасу)", kk: "Нұра (Қарасу)", en: "Nura (Karasu)" },
  "MS_35497": { ru: "Жарык", kk: "Жарық", en: "Zharyk" },
  "MS_35522": { ru: "Карауылкелды", kk: "Қарауылкелді", en: "Karauylkeldy" },
  "MS_35532": { ru: "Мугалжар", kk: "Мұғалжар", en: "Mugalzhar" },
  "MS_35563": { ru: "Улытау", kk: "Ұлытау", en: "Ulytau" },
  "MS_35671": { ru: "Жезказган", kk: "Жезқазған", en: "Zhezkazgan" },
  "MS_35700": { ru: "Атырау", en: "Atyrau" },
  "MS_35746": { ru: "Аральск", kk: "Арал", en: "Aralsk" },
  "MS_35816": { ru: "Опорный", en: "Oporny" },
  "MS_35849": { ru: "Казалинск", kk: "Қазалы", en: "Kazaly" },
  "MS_35925": { ru: "Сам", en: "Sam" },
  "MS_35927": { ru: "Бейнеу", en: "Beyneu" },
  "MS_35953": { ru: "Жосалы", en: "Zhosaly" },
  "MS_35969": { ru: "Злиха", en: "Zlikha" },
  "MS_36003": { ru: "Павлодар", en: "Pavlodar" },
  "MS_36012": { ru: "Щербакты", kk: "Шарбақты", en: "Sharbakty" },
  "MS_36015": { ru: "Аккулы", kk: "Аққулы", en: "Akkuly" },
  "MS_36152": { ru: "Семиярка", en: "Semiyarka" },
  "MS_36177": { ru: "Семей", en: "Semey" },
  "MS_36208": { ru: "Риддер", en: "Ridder" },
  "MS_36394": { ru: "Шар", en: "Shar" },
  "MS_36397": { ru: "Жангизтобе", kk: "Жаңғызтөбе", en: "Zhangiztobe" },
  "MS_36428": { ru: "Улкен Нарын", kk: "Үлкен Нарын", en: "Ulken Naryn" },
  "MS_36498": { ru: "Баршатас", en: "Barshatas", noteRu: "WMO 36498 · Абайская обл.", noteEn: "WMO 36498 · Abai Region" },
  "MS_36535": { ru: "Кокпекты", kk: "Көкпекті", en: "Kokpekty" },
  "MS_36619": { ru: "Жуз-Агаш", kk: "Жүзағаш", en: "Zhuz-Agach" },
  "MS_36643": { ru: "Аксуат", kk: "Ақсуат", en: "Aksuat" },
  "MS_36665": { ru: "Зайсан", en: "Zaysan" },
  "MS_36729": { ru: "Ушарал", kk: "Үшарал", en: "Usharal" },
  "MS_36806": { ru: "Достык", kk: "Достық", en: "Dostyk" },
  "MS_38001": { ru: "Форт-Шевченко", en: "Fort-Shevchenko" },
  "MS_38008": { ru: "Тущыбек", kk: "Тұщыбек", en: "Tushchybek" },
  "MS_38051": { ru: "Карак", kk: "Қарақ", en: "Karak" },
  "MS_38062": { ru: "Кызылорда", kk: "Қызылорда", en: "Kyzylorda" },
  "MS_38069": { ru: "Шиели", kk: "Шиелі", en: "Shieli" },
  "MS_38099": { ru: "Мойынкум", kk: "Мойынқұм", en: "Moyynkum" },
  "MS_38196": { ru: "Ачисай", kk: "Ащысай", en: "Achysai" },
  "MS_38198": { ru: "Туркестан", kk: "Түркістан", en: "Turkestan" },
  "MS_38201": { ru: "Шолаккорган", kk: "Шолаққорған", en: "Sholakkorgan" },
  "MS_38207": { ru: "Шаян", en: "Shayan" },
  "MS_38222": { ru: "Толе Би", kk: "Төле би", en: "Tole Bi" },
  "MS_38232": { ru: "Аккудук", kk: "Аққұдық", en: "Akkuduk" },
  "MS_38301": { ru: "Кызылкум", kk: "Қызылқұм", en: "Kyzylkum" },
  "MS_38316": { ru: "Арысь", kk: "Арыс", en: "Arys" },
  "MS_38328": { ru: "Шымкент", en: "Shymkent" },
  "MS_38334": { ru: "Аул Турара Рыскулова", kk: "Тұрар Рысқұлов ауылы", en: "Turar Ryskulov" },
  "MS_38439": { ru: "Шардара", en: "Shardara" },
};

const STATION_BY_RAW_NAME: Record<string, StationCanonicalEntry> = {
  "r?bezh?nskoe": { ru: "Рубежинское", en: "Rubezhinskoye" },
  "barshatas / imeni stalina": { ru: "Баршатас", en: "Barshatas" },
  "semipalatinsk": { ru: "Семей", en: "Semey" },
  "aktjubinsk": { ru: "Актобе", kk: "Ақтөбе", en: "Aktobe" },
  "kustanai": { ru: "Костанай", kk: "Қостанай", en: "Kostanay" },
  "krasnoarmejsk / taiynsha": { ru: "Тайынша", en: "Taiynsha" },
  "uricky": { ru: "Сарыколь", kk: "Сарыкөл", en: "Sarykol" },
  "bol'soe narymskoe": { ru: "Улкен Нарын", kk: "Үлкен Нарын", en: "Ulken Naryn" },
  "petropavlovsk": { ru: "Петропавловск", kk: "Петропавл", en: "Petropavl" },
  "petropavlovsk / bishkul'": { ru: "Петропавловск (Бишкуль)", en: "Petropavl (Bishkul)" },
  "blacoveschenka": { ru: "Благовещенка", en: "Blagoveshchenka" },
  "kokpekty": { ru: "Кокпекты", kk: "Көкпекті", en: "Kokpekty" },
  "sucinsk": { ru: "Щучинск", en: "Shchuchinsk" },
  "balkasino": { ru: "Балкашино", en: "Balkashino" },
  "kokshetay": { ru: "Кокшетау", kk: "Көкшетау", en: "Kokshetau" },
  "балкаш": { ru: "Балхаш", kk: "Балқаш", en: "Balkhash" },
  "ulutau / ulyta?": { ru: "Улытау", kk: "Ұлытау", en: "Ulytau" },
  "aksuat / aqs?at": { ru: "Аксуат", kk: "Ақсуат", en: "Aksuat" },
  "golubovka / gol?bovka": { ru: "Голубовка", en: "Golubovka" },
  "leninogorsk": { ru: "Риддер", en: "Ridder" },
  "kzyl-orda": { ru: "Кызылорда", kk: "Қызылорда", en: "Kyzylorda" },
  "akmola": { ru: "Астана", en: "Astana" },
  "druzba / dostyq": { ru: "Достык", kk: "Достық", en: "Dostyk" },
  "usharal / uc-aral / üsharal": { ru: "Ушарал", kk: "Үшарал", en: "Usharal" },
};

function sanitizeFallbackName(raw: string): string {
  // Replace accidental Latin homoglyphs in Cyrillic names (e.g., "Aлматы", "Kеген")
  let cleaned = raw.trim();
  if (/[А-Яа-яЁё]/.test(cleaned)) {
    cleaned = cleaned
      .replace(/^A(?=[а-яё])/, "А")
      .replace(/^K(?=[а-яё])/, "К")
      .replace(/^C(?=[а-яё])/, "С")
      .replace(/^O(?=[а-яё])/, "О")
      .replace(/^P(?=[а-яё])/, "Р")
      .replace(/^T(?=[а-яё])/, "Т")
      .replace(/^H(?=[а-яё])/, "Н")
      .replace(/^M(?=[а-яё])/, "М")
      .replace(/^E(?=[а-яё])/, "Е");
  }
  // Remove Soviet legacy suffixes and broken encoding characters
  cleaned = cleaned
    .replace(/\s*\/\s*imeni\s+stalina\b/gi, "")
    .replace(/\s*\/\s*[^/]*\?[^/]*/g, "")
    .replace(/\?/g, "")
    .replace(/['’`]/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  return cleaned || "—";
}

function pickCanonical(entry: StationCanonicalEntry, lang: UiLang): string {
  if (lang === "en") return entry.en;
  if (lang === "kk" && entry.kk) return entry.kk;
  return entry.ru;
}

export function normalizeStationDisplay(
  station: StationDisplayInput,
  lang: UiLang = "ru",
  duplicateNames?: ReadonlySet<string>,
): NormalizedStationDisplay {
  const id = String(station.station_id || "").trim();
  const rawName = String(station.station_name || "").trim();
  const rawLower = rawName.toLowerCase();

  const entry = STATION_BY_ID[id] ?? STATION_BY_RAW_NAME[rawLower];
  const name = entry ? pickCanonical(entry, lang) : sanitizeFallbackName(rawName || id);
  const region = String(station.region_ru || "").trim();

  const parts: string[] = [];
  if (region) parts.push(region);
  if (entry?.noteRu || entry?.noteEn) {
    parts.push(lang === "en" ? (entry.noteEn || entry.noteRu || "") : (entry.noteRu || ""));
  } else if (duplicateNames?.has(name.toLowerCase()) && id) {
    parts.push(`ID ${id.replace(/^MS_/, "WMO ")}`);
  }

  return {
    name,
    region,
    subtitle: parts.filter(Boolean).join(" · "),
  };
}

export function findDuplicateStationNames(
  stations: readonly StationDisplayInput[],
  lang: UiLang = "ru",
): Set<string> {
  const counts = new Map<string, number>();
  for (const st of stations) {
    const normalized = normalizeStationDisplay(st, lang).name.toLowerCase();
    counts.set(normalized, (counts.get(normalized) ?? 0) + 1);
  }
  const dupes = new Set<string>();
  for (const [name, count] of counts.entries()) {
    if (count > 1) dupes.add(name);
  }
  return dupes;
}
