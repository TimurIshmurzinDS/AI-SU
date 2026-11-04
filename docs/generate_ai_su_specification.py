"""Generate the Russian AI-Su product/technical specification from repository facts.

Run from the repository root: python docs/generate_ai_su_specification.py
"""

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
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
    "title": ParagraphStyle("title", fontName="ArialSpecBold", fontSize=27, leading=32, textColor=INK, spaceAfter=11),
    "intro": ParagraphStyle("intro", fontName="ArialSpec", fontSize=11, leading=17, textColor=MUTED, spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName="ArialSpecBold", fontSize=18, leading=23, textColor=INK, spaceBefore=2, spaceAfter=10),
    "h2": ParagraphStyle("h2", fontName="ArialSpecBold", fontSize=11.5, leading=16, textColor=INK, spaceBefore=13, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="ArialSpec", fontSize=9.3, leading=14.3, textColor=INK, spaceAfter=7, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="ArialSpec", fontSize=8.4, leading=12.3, textColor=MUTED, spaceAfter=6),
    "table": ParagraphStyle("table", fontName="ArialSpec", fontSize=8.3, leading=12, textColor=INK),
    "tablehead": ParagraphStyle("tablehead", fontName="ArialSpecBold", fontSize=8.3, leading=12, textColor=INK),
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
    obj.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PAPER),
        ("LINEBELOW", (0, 0), (-1, 0), .7, RULE),
        ("LINEBELOW", (0, 1), (-1, -2), .35, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return obj


def heading(number: str, title: str, lead: str) -> list:
    return [p(f"ТЕХНИЧЕСКАЯ СПЕЦИФИКАЦИЯ  /  {number}", "kicker"), p(title, "h1"), p(lead, "intro"), HRFlowable(width="100%", thickness=.7, color=RULE), Spacer(1, 9)]


story: list = []

# 1 - purpose and boundary
story += [p("AI-SU  /  КАЗАХСТАН  /  02.11.2026", "kicker"), Spacer(1, 20), p("Спецификация платформы<br/>AI-Su", "title")]
story += [p("Гидрология, водные ресурсы и гидроэнергетика. Фактический состав приложения и границы его данных по состоянию на 2 ноября 2026 года.", "intro"), HRFlowable(width="100%", thickness=1, color=BLUE), Spacer(1, 20)]
story += section("Назначение", "AI-Su объединяет каталог источников и наборов данных, карту, аналитические инструменты, агентное исследование и сохранённые отчёты. Платформа ориентирована на Казахстан и учитывает бассейновый контекст. Она помогает исследовать доступные факты и их происхождение; наличие интерфейса не означает полноту данных по каждому объекту или периоду.")
story += section("Состав поставки", "Клиентское приложение построено на React и Vite. FastAPI предоставляет маршруты аутентификации, аналитики, карты, источников, отчётов и операций. Данные размещаются в PostgreSQL DWH и приложенческой базе; GraphDB используется для семантических связей и происхождения. Пространственный реестр и дополнительные GIS/EO-компоненты подключаются в соответствующих профилях развёртывания.")
story += [p("Граница документа", "h2")]
story += bullets([
    "Описаны реализованные маршруты и проверяемые ограничения, без проектных обещаний и вымышленных количественных показателей.",
    "Текущие числа объектов, строк, наблюдений и доступность сервисов следует читать в работающем приложении: они зависят от загруженного снимка и состояния интеграций.",
    "Научные статьи и контактные адреса добавляются отдельно после предоставления и согласования; этот документ не выдаёт их за уже опубликованные.",
])
story += [Spacer(1, 18), table(("Компонент", "Роль"), [
    ("React / Vite", "Защищённые рабочие страницы и трёхъязычный интерфейс."),
    ("FastAPI", "Проверка доступа и серверные контракты; аналитика и отчёты."),
    ("PostgreSQL DWH / GraphDB", "Табличные факты и канонические связи с происхождением."),
], [155, 347]), PageBreak()]

# 2 - UI
story += heading("02", "Рабочие разделы", "Навигация связывает представления одних и тех же доступных данных, сохраняя границы каждого метода.")
story += [table(("Раздел", "Назначение и результат"), [
    ("Обзор", "Показывает доступность каталога и графа, число наборов данных и графовые показатели только при ответе соответствующего источника."),
    ("Карта", "Поиск и просмотр гидрообъектов, постов, водоёмов, слоёв, пространственных и EO-сведений при наличии подтверждённой геометрии."),
    ("Energy Data Lake", "Каталог таблиц и представлений DWH, столбцы, связи, предпросмотр строк, источники и граф знаний."),
    ("Аналитика", "Исследование выбранного набора данных, статистика, фильтры, графики и сохранённые визуализации."),
    ("ИИ-агенты / Отчёты", "Диалог, доказательные ответы и отдельная библиотека сохранённых результатов с поиском и просмотром источников."),
    ("Автоматизация", "Состояние и доступные действия по плановым процессам в рамках прав учётной записи."),
    ("О проекте / Профиль", "Материалы проекта, команда и параметры собственной учётной записи."),
], [125, 377])]
story += section("Переходы между разделами", "Из выбранного набора Data Lake доступен переход в табличную аналитику с идентификатором набора в URL. Набор проверяется по загруженному каталогу; неизвестное имя не запускает произвольный запрос. Отчёт можно открыть по прямой ссылке с его числовым ID. Недавно открытые разделы хранятся в сессии браузера для текущего пользователя и не являются журналом аудита.")
story += section("Состояния интерфейса", "Загрузка, недоступность и пустой результат показываются отдельно там, где источник предоставляет соответствующий статус. Отсутствующее значение не заменяется нулём. На узком экране таблицы можно прокручивать по горизонтали; полный набор столбцов остаётся доступен.")
story += [PageBreak()]

# 3 - flow and evidence
story += heading("03", "Данные и прослеживаемость", "Значение аналитического результата определяется его источником, областью применимости и процедурой получения.")
story += [table(("Слой", "За что отвечает"), [
    ("Реестр источников", "Идентификаторы источников, область применимости, стадии обработки и доступные сведения об обновлении."),
    ("Сырой / нормализованный", "Исходные активы и извлечённые записи с контролем происхождения и преобразований."),
    ("DWH", "Канонические сущности, наблюдения, временные ряды и аналитические представления."),
    ("Граф знаний", "Типы объектов, подтверждённые отношения и связи происхождения; количество триплетов не равно количеству объектов."),
    ("Пространственные данные", "Физические геометрии, репрезентативные точки и зоны EO-анализа имеют разные роли и не подменяют друг друга."),
    ("EO-продукты", "Сцены, входные данные, маски, метрики и артефакты с явным статусом качества и происхождения."),
], [145, 357])]
story += section("Путь запроса", "Источник регистрируется и обрабатывается парсером; канонизация связывает запись с объектом и географическим контекстом. DWH, граф и пространственный реестр хранят разные представления. API возвращает подходящие данные в карту, Data Lake, аналитику или агентный ответ. Технические детали отчёта содержат доступные ссылки на доказательства и ограничения, если они были получены.")
story += section("Правило интерпретации", "Справочный контур, зона спутникового поиска и физическая граница водоёма не равнозначны. Наличие объекта в каталоге не доказывает наличие наблюдений. Значения, выведенные из спутниковых данных, следует читать вместе с датой, зоной, профилем расчёта и статусом валидации.")
story += [PageBreak()]

# 4 - API and access
story += heading("04", "Контракты и доступ", "Клиент использует существующие серверные маршруты; права на операции проверяются сервером.")
story += [table(("Группа API", "Использование"), [
    ("/api/auth/*", "Вход, выход, получение текущего пользователя, изменение и восстановление пароля."),
    ("/api/analytics/catalog, /datasets/*", "Каталог, профиль и строки набора; ответы зависят от доступности DWH."),
    ("/api/analytics/explore, /query", "Ограниченные аналитические запросы и исследование выбранных данных."),
    ("/api/analytics/graph, /api/analytics/map/*", "Сводка графа, поисковые/картографические представления и профиль объекта."),
    ("/api/agent-hub/*", "Диалоги, решения, дайджесты, сохранённые отчёты и плановые процессы."),
    ("/api/eo/*, /api/gis/qgis/*", "EO-статусы и продукты, геометрии, GIS-слои при доступной интеграции."),
], [173, 329])]
story += section("Аутентификация", "Рабочие маршруты приложения защищены. FastAPI принимает токен авторизации или сессионный cookie, проверяет активность учётной записи и возвращает 401/403 при отсутствии или недостаточности доступа. Отчёты и диалоги запрашиваются в контексте текущего пользователя.")
story += section("Привилегированные действия", "Серверный guard администратора применяется к ряду операций импорта EO, запуска и изменения расписания. Отображение кнопки само по себе не даёт право на действие. Точная доступность зависит от роли и серверной конфигурации; обычный просмотр доступных данных не равен праву изменять источники.")
story += [PageBreak()]

# 5 - scientific caution
story += heading("05", "Аналитические ограничения", "Платформа показывает измерения, расчёты и выводы вместе с их границами применимости.")
story += section("Табличное исследование", "Рабочее место аналитики использует наборы из разрешённого каталога, выбор полей, фильтры, группировки и описательные статистики. Числа нельзя переносить между несопоставимыми единицами, объектами и периодами без проверки. Недоступная выборка отображается как ошибка или отсутствие данных, а не как наблюдаемый ноль.")
story += section("Пространственные и спутниковые результаты", "Координата объекта может быть репрезентативной точкой, а не геометрией реки или водоёма. Площадь водной поверхности не является объёмом воды без подтверждённой зависимости площадь-объём. Облака, лёд, покрытие сцены, выбор зоны и порог классификации влияют на спутниковую оценку. Расчётная площадь не является автоматически официальным измерением.")
story += section("Причинность и полнота", "Статистическая связь не доказывает причину изменения. Расход на гидропосту не равен расходу через турбину. Для полного водного баланса нужны осадки, испарение, водозабор, изменение запасов и другие компоненты; они доступны не для каждого объекта и периода.")
story += section("Агентные выводы", "Decision Agent извлекает факты через ограниченные серверные инструменты и фиксирует доступные доказательства. При недостаточности или конфликте свидетельств ответ должен сохранять неопределённость; язык модели не превращает неполный ряд в доказанный тренд. Провайдер и применённые источники зависят от серверной конфигурации и конкретного запроса.")
story += [p("Исследовательские публикации", "h2"), p("Ссылки на статьи и внешние научные материалы включаются только после предоставления проверенных библиографических данных. Настоящий документ описывает программную реализацию, а не служит рецензированной публикацией.")]
story += [PageBreak()]

# 6 - deployment and references
story += heading("06", "Эксплуатация и источники", "Доступность дополнительных сервисов и состав загруженных данных задаются профилем развёртывания.")
story += section("Профили", "Профиль core запускает приложение и две базы PostgreSQL: приложенческую и гидрологический DWH. Профиль full дополнительно включает GraphDB и QGIS при наличии разрешённых конфигурации и лицензии. Недоступность необязательной интеграции должна показываться как деградация соответствующего раздела, а не скрываться.")
story += section("Безопасность развёртывания", "Секреты, пароли, токены, лицензии и частные снимки данных не входят в этот PDF и не должны помещаться в репозиторий. Публичный доступ требует TLS и корректной конфигурации прокси. Резервирование обоих хранилищ PostgreSQL, GraphDB и манифестов источников выполняется по эксплуатационной документации.")
story += [p("Проверяемые источники этой редакции", "h2")]
story += bullets([
    "README.md - обзор возможностей, архитектуры и оговорок по данным.",
    "frontend/src/App.tsx и страницы приложения - фактические маршруты и пользовательские действия.",
    "backend/analytics/routes.py, backend/agent_hub/routes.py, backend/auth/dependencies.py, backend/eo/routes.py - API и границы доступа.",
    "docs/container_deployment.md - состав профилей и эксплуатационные ограничения.",
    "docs/SURFACE_AREA_ANALYSIS_RU.md - методические границы анализа площади воды.",
])
story += [Spacer(1, 17), HRFlowable(width="100%", thickness=.7, color=RULE), Spacer(1, 12), p("Редакция 1.0  /  02.11.2026", "small"), p("Содержание основано на текущем коде и документации. После обновления маршрутов, прав или методики эта спецификация требует повторной проверки.", "small")]


def decorate(canvas, doc):
    canvas.saveState()
    width, height = doc.pagesize
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(.5)
    canvas.line(54, height - 43, width - 54, height - 43)
    canvas.setFont("ArialSpecBold", 8)
    canvas.setFillColor(BLUE)
    canvas.drawString(54, height - 34, "AI-SU")
    canvas.setFont("ArialSpec", 8)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(width - 54, height - 34, "СПЕЦИФИКАЦИЯ  /  02.11.2026")
    canvas.line(54, 45, width - 54, 45)
    canvas.drawString(54, 30, "AI-Su  ·  Казахстан")
    canvas.drawRightString(width - 54, 30, f"{doc.page:02d}")
    canvas.restoreState()


def generate(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(path), pagesize=(595.28, 841.89), leftMargin=54, rightMargin=54,
                            topMargin=64, bottomMargin=65, title="AI-Su - техническая спецификация",
                            author="AI-Su", subject="Фактический состав и ограничения платформы")
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)


if __name__ == "__main__":
    generate(PUBLIC)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(PUBLIC.read_bytes())
    print(PUBLIC)
    print(OUTPUT)
