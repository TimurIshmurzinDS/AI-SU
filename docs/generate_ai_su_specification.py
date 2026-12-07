"""Generate the Russian AI-Su product/technical specification PDF from repository facts.

Run from the repository root: python docs/generate_ai_su_specification.py
"""

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend" / "public" / "documents" / "ai-su-specification.pdf"
OUTPUT = ROOT / "output" / "pdf" / "ai-su-specification.pdf"
FONT_DIR = Path("C:/Windows/Fonts")

pdfmetrics.registerFont(TTFont("ArialSpec", str(FONT_DIR / "arial.ttf")))
pdfmetrics.registerFont(TTFont("ArialSpecBold", str(FONT_DIR / "arialbd.ttf")))
pdfmetrics.registerFontFamily("ArialSpec", normal="ArialSpec", bold="ArialSpecBold")

BLUE = colors.HexColor("#002FA7")
INK = colors.HexColor("#151A25")
MUTED = colors.HexColor("#505A69")
RULE = colors.HexColor("#D8DCE3")
PAPER = colors.HexColor("#F7F7F8")

styles = {
    "kicker": ParagraphStyle("kicker", fontName="ArialSpecBold", fontSize=9, leading=12, textColor=BLUE, spaceAfter=11),
    "title": ParagraphStyle("title", fontName="ArialSpecBold", fontSize=26, leading=31, textColor=INK, spaceAfter=11),
    "intro": ParagraphStyle("intro", fontName="ArialSpec", fontSize=10.8, leading=16.5, textColor=MUTED, spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName="ArialSpecBold", fontSize=17.5, leading=22.5, textColor=INK, spaceBefore=2, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="ArialSpecBold", fontSize=11.3, leading=15.5, textColor=INK, spaceBefore=12, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="ArialSpec", fontSize=9.2, leading=14.1, textColor=INK, spaceAfter=7, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="ArialSpec", fontSize=8.3, leading=12.2, textColor=MUTED, spaceAfter=6),
    "table": ParagraphStyle("table", fontName="ArialSpec", fontSize=8.2, leading=11.8, textColor=INK),
    "tablehead": ParagraphStyle("tablehead", fontName="ArialSpecBold", fontSize=8.2, leading=11.8, textColor=INK),
}


def p(text: str, style: str = "body") -> Paragraph:
    return Paragraph(text, styles[style])


def section(title: str, body: str) -> list:
    return [p(title, "h2"), p(body)]


def bullets(items: list[str]) -> list:
    return [p("<font color='#002FA7'>•</font>  " + item) for item in items]


def table(headers: tuple[str, ...], rows: list[tuple[str, ...]], widths: list[int]) -> Table:
    values = [[p(escape(x), "tablehead") for x in headers]]
    values += [[p(escape(x), "table") for x in row] for row in rows]
    obj = Table(values, colWidths=widths, repeatRows=1, hAlign="LEFT")
    obj.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), PAPER),
                ("LINEBELOW", (0, 0), (-1, 0), 0.7, RULE),
                ("LINEBELOW", (0, 1), (-1, -2), 0.35, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return obj


def heading(number: str, title: str, lead: str) -> list:
    return [
        p(f"ТЕХНИЧЕСКАЯ СПЕЦИФИКАЦИЯ  /  {number}", "kicker"),
        p(title, "h1"),
        p(lead, "intro"),
        HRFlowable(width="100%", thickness=0.7, color=RULE),
        Spacer(1, 9),
    ]


story: list = []

# 1 - purpose and architecture
story += [
    p("AI-SU  /  КАЗАХСТАН  /  07.12.2026  /  РЕДАКЦИЯ 2.0", "kicker"),
    Spacer(1, 18),
    p("Техническая спецификация<br/>платформы AI-Su Kazakhstan", "title"),
    p(
        "Гидрология, водные ресурсы, 4-уровневая гидроэнергетика, ML-прогнозирование погоды и доказательный ИИ-агент. "
        "Фактическая архитектура, модели, контракты API и границы данных по состоянию на 7 декабря 2026 года.",
        "intro",
    ),
    HRFlowable(width="100%", thickness=1, color=BLUE),
    Spacer(1, 16),
]
story += section(
    "Назначение и контур поставки",
    "AI-Su Kazakhstan — операционная и аналитическая платформа для оценки водно-энергетического потенциала Казахстана "
    "и трансграничного Или-Балхашского (Балхаш-Алакольского) бассейна. Поставка разделена на открытый репозиторий кода "
    "(GitHub: TimurIshmurzinDS/AI-SU), пакет данных, снимков БД/GraphDB, 67 ML-моделей и готового Docker-образа "
    "(Hugging Face: TimurIshmurzinDS/AI-Su-dataset, 4,86 ГБ) и опциональный LoRA-адаптер локальной LLM "
    "(Hugging Face: TimurIshmurzinDS/AI-Su-model-8b).",
)
story += [
    Spacer(1, 6),
    table(
        ("Слой / компонент", "Технология и роль"),
        [
            ("Frontend SPA", "React 19 + TypeScript + Vite 6 + Tailwind CSS + Leaflet + Recharts/ECharts (RU / KK / EN)."),
            ("Backend API", "FastAPI (139 REST-маршрутов), SQLAlchemy, Argon2 + JWT, Fernet, APScheduler."),
            ("Хранилища данных", "PostgreSQL App DB + PostgreSQL/PostGIS DWH (84 таблицы, 46 витрин, 20,2 млн строк) + 9 Gold Parquet."),
            ("Граф знаний и ГИС", "Ontotext GraphDB (554 591 триплетов, 465 сущностей, 820 связей, 27 классов) + QGIS Server WMS."),
            ("ML-погода и гидроэнергетика", "Hybrid Weather Fusion v4.0 (67 моделей + 9 CQR, 119 станций) + 4-уровневый расчёт Т1–Т4, Tree-DP, SLSQP/BEP/HiGHS MILP."),
            ("ИИ-агенты", "Decision Agent (18 read-only инструментов, CRAG, Numeric Firewall, составные запросы) + Data Digest; AI-SU Local (8010) / Claude."),
        ],
        [145, 357],
    ),
    PageBreak(),
]

# 2 - UI & Modules
story += heading("02", "Рабочие разделы интерфейса", "Единые верифицированные источники данных во всех представлениях SPA.")
story += [
    table(
        ("Маршрут", "Назначение и ключевые элементы"),
        [
            ("/dashboard", "Полноширинная 12-колоночная панель (max-width 2200px): 5 KPI, таблица 9 ГЭС, каскад HydroRIVERS Т1–Т4, прогноз 72 ч, 6 метеопредупреждений, 8 бассейнов, 5 отчётов и быстрый вопрос агенту."),
            ("/map", "Интерактивная карта (Leaflet + QGIS WMS + 7-дневные COG-растры и векторы ветра + EO ДЗЗ + Chat-to-Map GeoJSON overlay)."),
            ("/data-lake", "Каталог 130 наборов данных DWH (84 таблицы + 46 витрин), схема колонок, предпросмотр строк и граф-инспектор GraphDB."),
            ("/analytics", "3 вкладки: ?tab=hydro (Т1–Т4, Tree-DP, CMIP6, оптимизация SLSQP/BEP/HiGHS, калькулятор створа), ?tab=weather (119 станций v4.0, IFS/GFS/ICON, риски, точность), ?tab=dwh (EDA-конструктор)."),
            ("/agents, /reports", "Диалог с Decision Agent (составные запросы, словесные даты RU/KK/EN, проверка горизонта) и независимое хранилище отчётов с экспортом Markdown."),
            ("/automation, /settings, /profile", "Расписание APScheduler, принудительная сверка ML-погоды, управление LLM-провайдером, ключами Fernet, паролем и профилем."),
        ],
        [120, 382],
    )
]
story += section(
    "Состояния и целостность UI",
    "Отсутствующие измерения отображаются явно («—» или статус недоступности) и никогда не подменяются нулём. "
    "Вероятностные метеопредупреждения и прогнозы выработки ГЭС помечаются как ML/NWP-прогноз, а не телеметрия SCADA "
    "или официальное наблюдение Казгидромета.",
)
story += [PageBreak()]

# 3 - Hydropower & Weather ML
story += heading("03", "Расчётные модули: гидроэнергетика и ML-погода", "Математическая модель 4 уровней гидропотенциала и гибридный погодный ансамбль v4.0.")
story += section(
    "4-уровневый гидроэнергетический потенциал и оптимизация",
    "Модуль backend/analytics/hydropower_potential.py реализует вложенный расчёт Т1 (Валовой) -> Т2 (Технический, с учётом "
    "потерь Дарси–Вейсбаха и КПД турбин) -> Т3 (Экономический, LCOE <= $0,10/кВт·ч) -> Т4 (Устойчивый, с экологическим стоком "
    "по методу Теннанта 20–30%). Для речной сети HydroRIVERS (19 408 участков) применяется точный алгоритм Tree-DP без двойного "
    "счёта стока (Т1 = 2929,9 МВт -> Т4 = 347,3 МВт). Для действующего флота (9 ГЭС, 812,69 МВт): Т4 = 2651,37 ГВт·ч/год, "
    "P90 = 209,59 МВт, LCOE = $0,0549/кВт·ч, верификация по DWH (2019–2025 гг.) = 2217,9 ГВт·ч/год по 3 крупнейшим ГЭС.",
)
story += section(
    "Водосберегающая оптимизация и климатические стресс-тесты",
    "Модуль backend/analytics/hydropower_optimizer.py объединяет 3 рычага: оптимизацию кривых водохранилищ (SLSQP), "
    "агрегатную диспетчеризацию в зоне максимального КПД (BEP) и оптимизацию портфеля реновации/расширения (HiGHS MILP "
    "в бюджете $200M с 50-летним аудитом заиления Бруна). Суммарный резерв без истощения оз. Балхаш: +484,49 ГВт·ч/год "
    "(+18,27%, −314,9 тыс. т CO2/год). Поддерживаются стресс-тесты CMIP6 (SSP2-4.5, SSP5-8.5, строгий экосток 30%, влажный сценарий).",
)
story += section(
    "AI-SU Hybrid Weather Fusion v4.0 ULTIMATE и официальный реконсилятор",
    "Погодный контур (backend/weather/ai_su_ml.py) включает 67 обученных моделей (PyTorch Tabular ResNet 61,9% + XGBoost 16,8% "
    "+ LightGBM 16,2% + CatBoost 5,1% + 5 региональных MoE-экспертов) и 9 CQR-моделей квантильных коридоров P10–P90 по 119 "
    "активным станциям РК (Test 2025–2026: MAE +24 ч = +/-1,29 °C по РК и +/-1,13 °C в Балхаш-Алакольском бассейне). "
    "Модуль backend/weather/official_reconciler.py (POST /api/weather/ml/reconcile-official, GET /api/weather/ml/reconciliation-status) "
    "выполняет адаптивную сверку с ECMWF IFS, NOAA GFS, DWD ICON и WMO/METAR без подмены факта прогнозом.",
)
story += [PageBreak()]

# 4 - Decision Agent & API
story += heading("04", "Decision Agent, REST API и безопасность", "18 защищённых инструментов, численный фаервол, 139 маршрутов API и модель RBAC.")
story += section(
    "Конвейер Decision Agent (backend/agent_hub/)",
    "Семантический движок (semantic_query_engine.py) и исследовательский агент выполняют до 5 раундов вызовов 18 read-only "
    "инструментов (гидрология, спутники ДЗЗ, погода v4.0, гидропотенциал, пространственный отбор spatial_site_query и безопасный "
    "обход GraphDB traverse_knowledge_graph по белому списку предикатов). Поддерживаются составные многодоменные запросы "
    "(погода + гидропотенциал в одном промпте с выделением погодных клауз), разбор словесных дат RU/KK/EN от date.today() "
    "и явный статус OUT_OF_HORIZON за пределами 7-дневного окна.",
)
story += bullets(
    [
        "Эпистемический контракт и CRAG-маршрутизация: статусы SATISFIED / INSUFFICIENT / CONFLICTING / NOT_APPLICABLE.",
        "Детерминированный численный фаервол (audit_numeric_claims): 0,0% численных галлюцинаций и 100,0% перехвата выдуманных чисел на 100-вопросном бенчмарке (AST Tool-Call Accuracy 96,0%).",
    ]
)
story += [
    Spacer(1, 6),
    table(
        ("Группа REST API", "Основные маршруты и контроль доступа"),
        [
            ("/api/health, /api/ready*", "Проверки App DB, DWH, миграций, artifact_store, GraphDB и QGIS (публично, без секретов)."),
            ("/api/auth/*", "Регистрация (первый пользователь = admin), JWT-вход, выход, смена пароля, SMTP/локальный сброс пароля."),
            ("/api/analytics/*", "Каталог DWH, EDA, конструктор графиков, GraphDB, карта v2, 4-уровневый гидропотенциал и оптимизация (Auth)."),
            ("/api/weather/*", "COG-тайлы, векторы ветра, ML-прогнозы v4.0 (119 станций), алерты, сверка с официальными NWP/METAR (Auth; reconcile: admin)."),
            ("/api/eo/*, /api/gis/qgis/*", "Спутниковые продукты открытой воды, экспорт CSV, прокси QGIS WMS (Read: Auth; Import/Jobs: admin)."),
            ("/api/agent-hub/*", "Чаты, Decision Agent, Data Digest, независимые отчёты, расписание APScheduler (изоляция по user_id; schedule: admin)."),
        ],
        [150, 352],
    ),
    PageBreak(),
]

# 5 - Deployment & References
story += heading("05", "Развёртывание, эксплуатация и источники", "Профили Docker, локальный запуск Windows и проверяемые первоисточники.")
story += section(
    "Развёртывание в Docker одной командой",
    "Скрипты scripts/quick_deploy.sh (Linux/macOS) и scripts/quick_deploy.ps1 (Windows) автоматически клонируют репозиторий "
    "AI-SU, скачивают датасет, снимки DWH/GraphDB, модели Weather ML v4.0 и образ контейнера из Hugging Face "
    "(TimurIshmurzinDS/AI-Su-dataset), генерируют криптографические секреты в .env, восстанавливают DWH и ждут 200 OK на /api/ready. "
    "Профили Compose: core (App + App DB + DWH + ML), full (+ GraphDB + QGIS), live-data (автосинхронизация NWP).",
)
story += section(
    "Локальная эксплуатация (Windows PowerShell)",
    "Скрипт scripts/start_platform_windows.ps1 -IncludeQgis сбрасывает прокси для 127.0.0.1, освобождает порт 8000 (включая "
    "осиротевшие дочерние процессы uvicorn multiprocessing.spawn), проверяет Docker-контейнеры инфраструктуры, запускает "
    "миграции backend.database.migrate, записывает .runtime/data/deployment-state.json и проверяет готовность через curl.exe --noproxy '*'.",
)
story += section(
    "Безопасность и ограничения",
    "Пароли хэшируются Argon2, токены подписываются JWT HS256, пользовательские ключи шифруются Fernet. Секреты, токены "
    "и лицензия GraphDB (graphdb.license) никогда не помещаются в репозиторий и PDF. Горизонт оперативного прогноза погоды "
    "ограничен 7-дневным скользящим окном; полный сырой архив ДЗЗ (> 60 ГБ) хранится отдельно от базового пакета поставки.",
)
story += [p("Проверяемые первоисточники редакции 2.0", "h2")]
story += bullets(
    [
        "docs/AI-SU_TECHNICAL_SPECIFICATION.md — полная инженерная спецификация (схемы DWH/GraphDB, формулы, 72 env-переменные).",
        "docs/AI-SU_USER_GUIDE.md — подробное руководство пользователя и справочник всех элементов интерфейса.",
        "docs/HYDROPOWER_POTENTIAL_CALCULATION_GUIDE.md — математическая методика 4-уровневого гидропотенциала.",
        "docs/forecast_sources.md и docs/container_deployment.md — источники NWP/METAR, реконсилятор и профили развёртывания.",
        "README.md — индекс репозитория, команды быстрого развёртывания и верификации.",
    ]
)
story += [
    Spacer(1, 14),
    HRFlowable(width="100%", thickness=0.7, color=RULE),
    Spacer(1, 10),
    p("Редакция 2.0  /  07.12.2026", "small"),
    p(
        "Документ сформирован из проверенного исходного кода репозитория TimurIshmurzinDS/AI-SU (ветка main). "
        "При изменении маршрутов API, моделей или методик требуется повторная генерация.",
        "small",
    ),
]


def decorate(canvas, doc):
    canvas.saveState()
    width, height = doc.pagesize
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.5)
    canvas.line(54, height - 43, width - 54, height - 43)
    canvas.setFont("ArialSpecBold", 8)
    canvas.setFillColor(BLUE)
    canvas.drawString(54, height - 34, "AI-SU KAZAKHSTAN")
    canvas.setFont("ArialSpec", 8)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(width - 54, height - 34, "ТЕХНИЧЕСКАЯ СПЕЦИФИКАЦИЯ  /  07.12.2026")
    canvas.line(54, 45, width - 54, 45)
    canvas.drawString(54, 30, "AI-Su  ·  Казахстан  ·  Редакция 2.0")
    canvas.drawRightString(width - 54, 30, f"{doc.page:02d}")
    canvas.restoreState()


def generate(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(path),
        pagesize=(595.28, 841.89),
        leftMargin=54,
        rightMargin=54,
        topMargin=64,
        bottomMargin=65,
        title="AI-Su Kazakhstan - Техническая спецификация",
        author="AI-Su",
        subject="Архитектура, данные, модели и ограничения платформы",
    )
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)


if __name__ == "__main__":
    generate(PUBLIC)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(PUBLIC.read_bytes())
    print(PUBLIC)
    print(OUTPUT)
