"""Build the Russian AI-Su user guide PDF. Run from the repository root with Python."""

from pathlib import Path
from shutil import copyfile
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend/public/documents/ai-su-user-guide.pdf"
OUTPUT = ROOT / "output/pdf/ai-su-user-guide.pdf"
FONT_DIR = Path("C:/Windows/Fonts")
pdfmetrics.registerFont(TTFont("ArialGuide", str(FONT_DIR / "arial.ttf")))
pdfmetrics.registerFont(TTFont("ArialGuideBold", str(FONT_DIR / "arialbd.ttf")))
pdfmetrics.registerFontFamily("ArialGuide", normal="ArialGuide", bold="ArialGuideBold")

BLUE, INK, MUTED, RULE = map(colors.HexColor, ("#002FA7", "#151A25", "#505A69", "#D8DCE3"))
styles = {
    "kicker": ParagraphStyle("kicker", fontName="ArialGuideBold", fontSize=9, leading=12, textColor=BLUE, spaceAfter=10),
    "title": ParagraphStyle("title", fontName="ArialGuideBold", fontSize=25, leading=31, textColor=INK, spaceAfter=12),
    "lead": ParagraphStyle("lead", fontName="ArialGuide", fontSize=11, leading=17, textColor=MUTED, spaceAfter=14),
    "heading": ParagraphStyle("heading", fontName="ArialGuideBold", fontSize=17.5, leading=22.5, textColor=INK, spaceAfter=10),
    "sub": ParagraphStyle("sub", fontName="ArialGuideBold", fontSize=11.5, leading=16, textColor=INK, spaceBefore=12, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="ArialGuide", fontSize=9.4, leading=14.6, textColor=INK, spaceAfter=7.5, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="ArialGuide", fontSize=8.4, leading=12, textColor=MUTED, spaceAfter=6),
}


def para(text: str, style: str = "body") -> Paragraph:
    return Paragraph(escape(text), styles[style])


def section(title: str, *paragraphs: str) -> list:
    return [para(title, "sub"), *(para(text) for text in paragraphs)]


def heading(title: str, lead: str) -> list:
    return [
        para("AI-SU / РУКОВОДСТВО ПОЛЬЗОВАТЕЛЯ / 07.12.2026", "kicker"),
        para(title, "heading"),
        para(lead, "lead"),
        HRFlowable(width="100%", thickness=0.7, color=RULE),
        Spacer(1, 9),
    ]


story = [
    para("AI-SU / РУКОВОДСТВО ПОЛЬЗОВАТЕЛЯ / РЕДАКЦИЯ 2.0", "kicker"),
    Spacer(1, 18),
    para("Работа с платформой AI-Su Kazakhstan", "title"),
    para(
        "Практическое руководство по панели управления, карте, Energy Data Lake, расчётам гидропотенциала, "
        "ML-прогнозу погоды, ИИ-агентам, отчётам, автоматизации и управлению учётной записью.",
        "lead",
    ),
    HRFlowable(width="100%", thickness=0.9, color=BLUE),
    Spacer(1, 16),
]
story += section(
    "Назначение платформы",
    "AI-Su Kazakhstan объединяет хранилище гидрометеорологических данных (PostgreSQL DWH), граф знаний (GraphDB), "
    "интерактивную карту с QGIS WMS и спутниковым ДЗЗ, инженерные расчёты 4-уровневого гидроэнергетического потенциала "
    "и оптимизации водохранилищ, ML-систему прогнозирования погоды (Hybrid Weather Fusion v4.0) и инструментального ИИ-агента "
    "с доказательным контролем (Decision Agent).",
)
story += section(
    "Содержание",
    "1. Вход, регистрация и навигация  |  2. Панель управления (/dashboard)  |  3. Карта (/map)  |  "
    "4. Energy Data Lake и аналитика (/data-lake, /analytics)  |  5. ИИ-агенты и отчёты (/agents, /reports)  |  "
    "6. Автоматизация, профиль и эксплуатация",
)
story += section(
    "Перед началом",
    "Откройте адрес платформы в браузере (в локальном развёртывании: http://127.0.0.1:5173 или http://127.0.0.1:8000). "
    "Первый зарегистрированный пользователь на чистой установке автоматически получает роль admin; последующие пользователи "
    "регистрируются с ролью user. В этом документе не приводятся пароли и API-ключи. Полная расширенная версия руководства "
    "доступна в репозитории: docs/AI-SU_USER_GUIDE.md.",
)

# 1. Auth & Navigation
story += [PageBreak(), *heading("1. Вход, регистрация и навигация", "Доступ к рабочим разделам, ролевая модель и глобальные элементы интерфейса.")]
story += section(
    "Регистрация, вход и восстановление пароля",
    "1. Перейдите на страницу входа (/login) или регистрации (/register). При регистрации укажите имя, email и пароль "
    "длиной не менее 12 символов с заглавной, строчной буквой и цифрой.",
    "2. Если пароль забыт, используйте форму восстановления (/forgot-password). При настроенном SMTP-сервере ссылка "
    "приходит на email; в локальном режиме разработки ссылка сброса отображается непосредственно в интерфейсе.",
)
story += section(
    "Разделы платформы",
    "Боковое и верхнее меню обеспечивают переход к разделам: «Обзор платформы» (/dashboard), «Карта» (/map), "
    "«Energy Data Lake» (/data-lake), «Аналитика» (/analytics), «ИИ-агенты» (/agents), «Отчёты» (/reports), "
    "«Автоматизация» (/automation), «Настройки» (/settings), «О проекте» (/about) и «Профиль» (/profile).",
    "В верхней панели доступны переключатели языка интерфейса (RU / KK / EN) и светлой или тёмной темы оформления.",
)

# 2. Dashboard
story += [PageBreak(), *heading("2. Панель управления (/dashboard)", "Полноширинная 12-колоночная оперативная сводка состояния бассейна и платформы.")]
story += section(
    "Верхняя строка KPI (5 показателей)",
    "1. Годовой потенциал ГЭС Или-Балхаша (Т4 устойчивый, ГВт·ч/год, 9 ГЭС, сравнение с архивным фактом DWH).",
    "2. Прогноз выработки ГЭС бассейна (+24 ч, МВт и загрузка от установленных 813 МВт по ML-прогнозу).",
    "3. Гарантированная мощность ГЭС (P90, МВт, обеспеченность >= 90% дней).",
    "4. Себестоимость генерации ГЭС (LCOE, USD/кВт·ч с учётом 20% экологического стока).",
    "5. Оперативные погодные риски (число станций с активными калиброванными предупреждениями по РК).",
)
story += section(
    "Гидроэнергетика и каскад HydroRIVERS",
    "Основная строка содержит таблицу 9 действующих ГЭС Или-Балхашского бассейна (мощность, архивный факт DWH, "
    "потенциал Т4, прогноз +24 ч и режим работы), а также интерактивный график каскада потенциала HydroRIVERS "
    "(Т1 Валовой -> Т2 Технический -> Т3 Экономический -> Т4 Устойчивый) и ленту прогноза выработки на +24/+48/+72 ч.",
)
story += section(
    "Оперативная сводка, бассейны и быстрый вопрос",
    "Нижний трёхколоночный блок объединяет 6 наиболее приоритетных метеопредупреждений по РК, распределение водных объектов "
    "по 8 водохозяйственным бассейнам Казахстана, 5 последних сохранённых отчётов и строку быстрого вопроса "
    "«Спросить Decision Agent…» с переходом на /agents?prompt=<текст>.",
)

# 3. Map
story += [PageBreak(), *heading("3. Карта водных ресурсов (/map)", "Интерактивная ГИС-карта Казахстана, погодные слои COG и спутниковый ДЗЗ.")]
story += section(
    "Навигация и бассейновые слои",
    "Карта построена на Leaflet с подключением слоёв QGIS WMS и национального каталога водных объектов. "
    "В боковой панели доступны поиск по названию, фильтрация по 8 бассейнам и типам объектов (гидропосты, ГЭС, водохранилища, "
    "озёра, реки), а также выбор карточки объекта с его профилем и связями в графе знаний.",
)
story += section(
    "Режимы: Прогноз погоды, Спутники ДЗЗ и Chat-to-Map",
    "В режиме прогноза (/map?workspace=forecast) отображаются 7-дневные COG-растры и векторные поля ветра моделей "
    "ECMWF IFS, NOAA GFS, DWD ICON и AI-SU v4.0 с выбором времени и легендой. В режиме ДЗЗ доступны спутниковые продукты "
    "открытой воды (Sentinel-2 / NDWI / JRC). Из ответов ИИ-агента кнопка «Показать на карте» открывает /map?overlay=agent "
    "с GeoJSON-выборкой подходящих створов и ГЭС.",
    "Отсутствие значения на карте или в карточке объекта не означает нулевое измерение; спутниковая площадь открытой воды "
    "не равна объёму водохранилища без калиброванной кривой батиметрии.",
)

# 4. Data Lake & Analytics
story += [PageBreak(), *heading("4. Energy Data Lake и Аналитика (/data-lake, /analytics)", "Каталог 130 наборов данных, 4-уровневый гидропотенциал и ML-погода v4.0.")]
story += section(
    "Energy Data Lake и Граф знаний (/data-lake)",
    "Раздел показывает 84 таблицы и 46 аналитических представлений PostgreSQL DWH, метаданные столбцов, предпросмотр строк "
    "и интерактивный инспектор графа знаний Ontotext GraphDB (554 591 триплетов, 465 сущностей, 820 связей, 27 классов). "
    "Любой набор можно открыть напрямую в табличном конструкторе аналитики.",
)
story += section(
    "Аналитика: Гидропотенциал (?tab=hydro)",
    "Включает 4 подвкладки: «Бассейн и 4 уровня» (воронка Т1–Т4, Tree-DP по 19 408 участкам HydroRIVERS, сценарии CMIP6 "
    "SSP2-4.5 / SSP5-8.5, 72-часовой веер P10–P50–P90, таблица верификации 10 ГЭС), «Детальный разбор ГЭС» (паспорт, "
    "помесячный гидрограф, кривая обеспеченности, структура LCOE), «Оптимизация (Энергия + Вода)» (SLSQP водохранилищ, "
    "BEP турбин, портфель HiGHS MILP, аудит заиления Бруна, 25-летний робастный анализ) и «Калькулятор своего створа».",
)
story += section(
    "Аналитика: ML-прогноз погоды (?tab=weather) и DWH-конструктор (?tab=dwh)",
    "Вкладка погоды отображает 7-дневные прогнозы по 119 станциям РК от ансамбля AI-SU Hybrid Weather Fusion v4.0 "
    "(Tabular ResNet + XGBoost + LightGBM + CatBoost + CQR P10–P90), сравнение с IFS / GFS / ICON, калиброванные риски "
    "(WMO/ECMWF), статус адаптивной сверки с официальными NWP/METAR и аудит точности на Test 2025–2026 (MAE +/-1,29 °C по РК). "
    "Вкладка DWH позволяет строить и сохранять пользовательские графики (ECharts) без написания произвольного SQL.",
)

# 5. Agents & Reports
story += [PageBreak(), *heading("5. ИИ-агенты и Отчёты (/agents, /reports)", "Доказательный Decision Agent, составные запросы и независимая библиотека отчётов.")]
story += section(
    "Работа с Decision Agent и Data Digest",
    "В разделе «ИИ-агенты» можно вести несколько независимых чатов, переключаться между Decision Agent (18 защищённых "
    "read-only инструментов DWH/GraphDB/GIS/EO/Weather) и Data Digest (сводки состояния данных), а также выбирать модель "
    "(AI-SU Local на порту 8010 или облачный Claude). При выборе AI-SU Local облачные провайдеры не вызываются.",
    "Decision Agent поддерживает составные многодоменные запросы (например, прогноз погоды по Атырау + анализ "
    "гидроэнергетического потенциала Или-Балхашского бассейна в одном вопросе), выводя структурированный ответ с "
    "нумерованными разделами (## 1., ## 2.) и раздельной привязкой географии. Поддерживаются словесные даты (RU/KK/EN) "
    "с явным предупреждением OUT_OF_HORIZON при выходе за доступное 7-дневное окно. Все числа сверяются детерминированным "
    "численным фаерволом (audit_numeric_claims).",
)
story += section(
    "Независимая библиотека отчётов (/reports)",
    "Все сформированные ответы сохраняются в таблице отчётов независимо от истории чатов (удаление чата не удаляет отчёты). "
    "Доступны поиск, фильтрация по типу (Решение / Данные / Загрузка данных), скрытие ошибок, просмотр доказательств и "
    "ограничений, экспорт в Markdown и удаление записи.",
)

# 6. Automation, Profile, Operations
story += [PageBreak(), *heading("6. Автоматизация, настройки и эксплуатация", "Планировщик ETL, управление ключами и перезапуск платформы.")]
story += section(
    "Автоматизация (/automation) и Настройки (/settings, /profile)",
    "Администратор может настраивать расписание ETL-парсера (APScheduler), запускать внеочередное обновление и просматривать "
    "журнал запусков, а также инициировать сверку ML-погоды с официальными моделями (/api/weather/ml/reconcile-official). "
    "В настройках управляются язык, тема, провайдер LLM, персональные зашифрованные API-ключи (Fernet) и смена пароля.",
)
story += section(
    "Перезапуск и развёртывание",
    "Локальный перезапуск в Windows PowerShell из корня репозитория: "
    "powershell -ExecutionPolicy Bypass -File .\\scripts\\start_platform_windows.ps1 -IncludeQgis. "
    "Скрипт освобождает порт 8000 (включая дочерние воркеры uvicorn), запускает контейнеры БД/GraphDB/QGIS, выполняет "
    "миграции, формирует .runtime/data/deployment-state.json и проверяет готовность /api/ready и фронтенда.",
    "Развёртывание в Docker одной командой (код с GitHub + данные и образ с Hugging Face): "
    "irm https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.ps1 | iex (Windows) или "
    "curl -fsSL https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.sh | bash (Linux/macOS).",
)
story += [
    Spacer(1, 14),
    para(
        "Редакция 2.0 / 07.12.2026. Подробный справочник всех кнопок, таблиц и формул см. в docs/AI-SU_USER_GUIDE.md "
        "и docs/AI-SU_TECHNICAL_SPECIFICATION.md.",
        "small",
    ),
]


def footer(canvas, doc):
    canvas.saveState()
    width, _ = doc.pagesize
    canvas.setStrokeColor(RULE)
    canvas.line(doc.leftMargin, 42, width - doc.rightMargin, 42)
    canvas.setFont("ArialGuide", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(doc.leftMargin, 27, "AI-Su Kazakhstan / Руководство пользователя (ред. 2.0 · 07.12.2026)")
    canvas.drawRightString(width - doc.rightMargin, 27, str(doc.page))
    canvas.restoreState()


PUBLIC.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
SimpleDocTemplate(
    str(PUBLIC),
    pagesize=(595.28, 841.89),
    leftMargin=54,
    rightMargin=54,
    topMargin=54,
    bottomMargin=62,
    title="AI-Su Kazakhstan - Руководство пользователя",
    author="AI-Su",
).build(story, onFirstPage=footer, onLaterPages=footer)
copyfile(PUBLIC, OUTPUT)
print(PUBLIC)
print(OUTPUT)
