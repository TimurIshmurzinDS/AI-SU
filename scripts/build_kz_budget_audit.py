from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import os
os.environ.setdefault("MPLCONFIGDIR", str(Path(__file__).resolve().parents[1] / ".matplotlib-cache"))
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


OUT_DIR = Path(__file__).resolve().parents[1] / "artifacts_budget_audit"
DOCX_PATH = OUT_DIR / "AI-SU_проверка_бюджетов_200-1000млн_рынок_КЗ_2026-10-22.docx"
XLSX_PATH = OUT_DIR / "AI-SU_реестр_цен_и_ссылок_рынок_КЗ_2026-10-22.xlsx"
CHART_PATH = OUT_DIR / "budget_comparison.png"


@dataclass
class Item:
    no: int
    name: str
    unit: str
    qty: float
    planned: float
    market: float
    status: str
    confidence: str
    note: str
    sources: list[tuple[str, str]] = field(default_factory=list)

    @property
    def planned_total(self) -> float:
        return self.qty * self.planned

    @property
    def market_total(self) -> float:
        return self.qty * self.market

    @property
    def delta(self) -> float:
        return self.market_total - self.planned_total


S = {
    "gpu": "https://eventtechnology.kz/kz/p132164017-videokarta-nvidia-quadro.html",
    "cpu": "https://www.apltech.kz/tovar/411704/amd-ryzen-threadripper-pro-7965wx-oem-100-000000885",
    "board": "https://greenprice.kz/materinskaja-plata-asus-pro-ws-wrx90e-sage-se-chernyj/",
    "ram": "https://itmag.kz/p/120192-samsung-32gb-ddr5-2rx8-5600mhz-ecc-rdimm/",
    "dgx": "https://orda-electronics.kz/shop/product/nvidia-dgx-spark",
    "r660": "https://a-lux.kz/servery/dell-poweredge/r660/",
    "imac": "https://catalog.asbck.kz/product/z1k5001dl",
    "precision": "https://e-katalog.kz/DELL-N104P3591EMEAVP.htm",
    "qnap_nas": "https://www.qnap.kz/catalog/TS-h3087XU-RP/",
    "hdd": "https://e-katalog.kz/SEAGATE-EXOS-X24.htm",
    "ssd": "https://over-shop.kz/catalog/servera_i_komplektuyushchie/ssd_dlya_servera/40611/",
    "qnap_nic": "https://www.apltech.kz/catalog/171/sistemy-hraneniya-dannyh/komplektuyuschie-dlya-sistemy-hraneniya-dannyh-shd/qnap",
    "lto_drive": "https://www.apltech.kz/spravochniki/hpe/tape-drives-and-blades/hpe-storage-rack-mount-kits",
    "lto_tape": "https://ai.cybershop.kz/catalog/product/440-BBJU/",
    "crs518": "https://shop.nag.kz/catalog/00001.kommutatory/mikrotik",
    "crs504": "https://shop.nag.kz/product/54268.crs504-4xq-in",
    "fortigate": "https://www.fortinet.com/products/next-generation-firewall/fortigate-120g-series",
    "cisco": "https://e-katalog.kz/ua/CISCO-CBS350-24P-4G.htm",
    "yubihsm": "https://www.yubico.com/product/yubihsm-2/",
    "rack": "https://ctech.kz/p83514416-apc-ar3100-shkaf.html",
    "ups": "https://www.apltech.kz/catalog/24/bespereboinoe-pitanie/istochniki-bespereboinogo-pitaniya-ibp-ups/vertiv",
    "axis_cam": "https://www.apltech.kz/catalog/224/videonablyudenie/ip-videokamery/axis",
    "axis_nvr": "https://zhedelis.kz/p122565362-videoregistrator-axis-s3008.html",
    "hid": "https://e-katalog.kz/list/612/hid/",
    "mavic": "https://drone.aero/product/mavic-3-enterprise/",
    "mavic_rtk": "https://drone.kz/product/modul-dji-mavic-3-enterprise-rtk-module/",
    "zed": "https://www.stereolabs.com/store/products/zed-x-starter-kit",
    "matrice": "https://dronestore.kz/product/matrice-350-rtk-worry-free-basic-combo/",
    "l2": "https://x-fly.kz/katalog/item/lidar_dji_zenmuse_l2/",
    "drtk": "https://aerostream.kz/ru/shop/%D0%BC%D0%BD%D0%BE%D0%B3%D0%BE%D1%84%D1%83%D0%BD%D0%BA%D1%86%D0%B8%D0%BE%D0%BD%D0%B0%D0%BB%D1%8C%D0%BD%D0%B0%D1%8F-%D1%81%D1%82%D0%B0%D0%BD%D1%86%D0%B8%D1%8F-dji-d-rtk-3/",
    "terra": "https://enterprise.dji.com/dji-terra",
    "ott": "https://www.ott.com/products/water-level-1/ott-netdl-500-data-logger-4/",
    "rls": "https://www.ott.com/products/water-level-1/ott-rls-500-radar-level-sensor-7/",
    "sonar": "https://kordil.com/distributorships/ohmex",
    "ysi": "https://seaguardgroup.kz/p114092407-mnogoparametricheskij-tsifrovoj-izmeritel.html",
    "vaisala": "https://geokurs-online.kz/catalog/aksessuary/aksessuary_raznoe/16534/",
    "teltonika": "https://www.security.kz/ru/catalog/marshrutizatory/rutx50-teltonika-promyshlennyy-5g-marshrutizator",
}


def src(label: str, key: str) -> list[tuple[str, str]]:
    return [(label, S[key])]


ITEMS = [
    Item(1, "GPU-станция: Threadripper PRO 7965WX, RTX PRO 6000 Blackwell 96 ГБ, 256 ГБ ECC, NVMe, 25GbE", "компл.", 2, 12.00, 17.50, "Недооценено", "Средняя", "Четыре ключевых компонента дают около 15,67 млн ₸; корпус, БП, охлаждение, SSD, 25GbE и сборка в этот минимум не входят.", [("RTX PRO 6000", S["gpu"]), ("Threadripper PRO 7965WX", S["cpu"]), ("WRX90E-SAGE SE", S["board"]), ("32 ГБ ECC RDIMM", S["ram"])]),
    Item(2, "NVIDIA DGX Spark, 128 ГБ unified memory, NVMe 4 ТБ", "шт.", 2, 3.10, 3.00, "Подтверждено", "Высокая", "Публичная цена под заказ в Казахстане.", src("Orda Electronics", "dgx")),
    Item(3, "Полка, питание и кабели для DGX Spark", "компл.", 2, 0.20, 0.20, "Только КП", "Низкая", "Композитная позиция; нужен перечень артикулов и длины кабелей.", []),
    Item(4, "Dell PowerEdge R660: Xeon Silver 4510, 128 ГБ ECC, 2×1,92 ТБ, 2×25GbE", "шт.", 2, 5.00, 6.50, "Нужна конфигурация", "Низкая", "Публичные цены относятся к иным конфигурациям; точный BOM Dell обязателен.", src("Линейка R660 в Казахстане", "r660")),
    Item(5, "Apple iMac 24 M4, 24 ГБ, SSD 1 ТБ", "шт.", 2, 1.25, 1.65, "Вероятно недооценено", "Средняя", "Точная конфигурация 24 ГБ/1 ТБ найдена у дистрибьютора без публичной цены; 24 ГБ/512 ГБ уже достигает около 1,49 млн ₸.", src("ASBC Kazakhstan", "imac")),
    Item(6, "Dell Precision 3591, 32 ГБ, SSD 1 ТБ, RTX 1000 Ada", "шт.", 2, 0.65, 1.097, "Недооценено", "Высокая", "Совпадающая конфигурация опубликована около 1,097 млн ₸.", src("E-Katalog KZ", "precision")),
    Item(7, "Монитор 27″ 4K, док-станция, клавиатура, мышь и гарнитура", "компл.", 2, 0.20, 0.20, "Условно достаточно", "Низкая", "Без моделей и интерфейсов сопоставимая проверка невозможна.", []),
    Item(8, "QNAP TS-h3087XU-RP, Xeon E-2378, 64 ГБ ECC", "шт.", 1, 7.00, 7.00, "Только КП", "Низкая", "Публичная карточка спецификации есть; цену и срок поставки запросить у партнёра QNAP.", src("QNAP Kazakhstan", "qnap_nas")),
    Item(9, "Seagate Exos X24 24 ТБ ST24000NM002H", "шт.", 24, 0.45, 0.612313, "Недооценено", "Высокая", "Для расчётного сопоставления взята опубликованная цена AplTech 612 313 ₸; другие ссылки приведены для контроля диапазона.", src("E-Katalog KZ", "hdd")),
    Item(10, "Samsung PM893 3,84 ТБ MZ7L33T8HBLT-00A07", "шт.", 4, 0.45, 1.456610, "Сильно недооценено", "Высокая", "Для сопоставления взята онлайн-цена Over-shop 1 456 610 ₸ точного артикула; клубная цена ниже и требует выполнения условий продавца.", src("Over-shop KZ", "ssd")),
    Item(11, "QNAP QXG-25G2SF-CX6", "шт.", 1, 0.80, 0.729, "Подтверждено", "Высокая", "Публичная цена около 0,729 млн ₸.", src("AplTech KZ", "qnap_nic")),
    Item(12, "HPE StoreEver LTO-9 Ultrium 45000, внешний SAS", "шт.", 1, 6.00, 6.00, "Только КП", "Низкая", "Найдено описание решения, но не публичная цена точного внешнего комплекта.", src("HPE/AplTech", "lto_drive")),
    Item(13, "Картридж LTO-9, 18 ТБ native", "шт.", 20, 0.12, 0.071057, "Завышено", "Высокая", "Для сопоставления взята цена Cybershop 71 057 ₸ за точный Dell 440-BBJU; наличие на дату проверки — 2 шт., поэтому объём 20 шт. требует КП.", src("Cybershop KZ", "lto_tape")),
    Item(14, "Настройка OpenZFS, NFS/SMB/S3, snapshots и LTO", "усл.", 1, 2.00, 2.00, "Только КП", "Низкая", "Работы оцениваются по трудоёмкости и критериям приёмки.", []),
    Item(15, "MikroTik CRS518-16XS-2XQ-RM", "шт.", 1, 1.50, 0.830997, "Завышено", "Высокая", "Для сопоставления взята цена NAG Kazakhstan 830 997 ₸; у NNCom опубликовано 888 000 ₸.", src("NAG Kazakhstan", "crs518")),
    Item(16, "MikroTik CRS504-4XQ-IN", "шт.", 1, 0.60, 0.393344, "Завышено", "Высокая", "Для сопоставления взята текущая цена каталога NAG Kazakhstan 393 344 ₸; отдельная карточка содержит более раннюю цену.", src("NAG Kazakhstan", "crs504")),
    Item(17, "Fortinet FortiGate 120G с UTP/FortiCare 3 года", "шт.", 1, 4.00, 4.00, "Только КП", "Низкая", "Лицензионный bundle зависит от SKU, регистрации сделки и уровня поддержки.", src("Fortinet 120G", "fortigate")),
    Item(18, "Cisco CBS350-24P-4G", "шт.", 1, 1.00, 0.670234, "Завышено", "Средняя", "E-Katalog публикует 670 234 ₸ и одновременно помечает модель устаревшей; наличие у продавца требуется подтвердить.", src("E-Katalog KZ", "cisco")),
    Item(19, "Комплект 25/100GbE и Cat6A", "компл.", 1, 3.00, 3.00, "Только КП", "Низкая", "Нужны количества DAC/AOC/SFP28/QSFP28, длины и производители.", []),
    Item(20, "Два интернет-канала и подключение", "компл.", 1, 2.00, 2.00, "Только КП", "Низкая", "Не указан срок предоплаты/абонентской платы и адрес объекта.", []),
    Item(21, "YubiHSM 2", "шт.", 2, 0.40, 0.40, "Нет публичной цены КЗ", "Низкая", "Ссылка на точную модель; запросить поставку и сертификаты у казахстанского интегратора.", src("Yubico", "yubihsm")),
    Item(22, "APC NetShelter SX AR3100 42U", "шт.", 1, 1.50, 0.840110, "Завышено", "Высокая", "CTech публикует 840 110 ₸, но товар отсутствует; цена является ориентиром, а не подтверждённой поставкой.", src("CTech KZ", "rack")),
    Item(23, "APC Metered Rack PDU", "шт.", 2, 0.70, 0.70, "Только КП", "Низкая", "Не указан артикул, ток, число фаз и розеток.", []),
    Item(24, "Vertiv Liebert GXT5, online UPS 10 кВА", "компл.", 1, 7.00, 1.889, "Сильно завышено", "Высокая", "Публичная цена самого ИБП около 1,86–1,89 млн ₸; батарейный шкаф учитывается отдельной строкой.", src("AplTech KZ", "ups")),
    Item(25, "Внешний батарейный шкаф", "компл.", 1, 3.00, 3.00, "Только КП", "Низкая", "Нужны точная модель, число модулей и расчёт автономии под фактической нагрузкой.", []),
    Item(26, "Кондиционер Mr Slim/Sky Air около 12,5 кВт с зимним комплектом", "шт.", 2, 4.00, 4.00, "Только КП", "Низкая", "Проверять как проект: наружный/внутренний блок, трасса, автоматика, монтаж.", []),
    Item(27, "Щит АВР, силовая разводка и монтаж", "компл.", 1, 4.00, 4.00, "Только КП", "Низкая", "Нужен однолинейный проект и обследование объекта.", []),
    Item(28, "Пожарная сигнализация и модульное тушение", "компл.", 1, 3.00, 3.00, "Только КП", "Низкая", "Стоимость зависит от объёма помещения и проекта пожарной безопасности.", []),
    Item(29, "APC NetBotz 250 и датчики", "компл.", 1, 1.50, 1.50, "Только КП", "Низкая", "Нужен точный состав датчиков и артикул базового блока.", []),
    Item(30, "Подготовка помещения и кабельные трассы", "компл.", 1, 2.00, 2.00, "Только КП", "Низкая", "Оценивается после обследования.", []),
    Item(31, "Заземление и защита от перенапряжений", "компл.", 1, 1.50, 1.50, "Только КП", "Низкая", "Оценивается после измерений и проекта.", []),
    Item(32, "Axis M3086-V", "шт.", 4, 0.25, 0.331500, "Недооценено", "Высокая", "Zhedelis публикует 331 500 ₸ за точный SKU 02832-001; при 7 шт. указана оптовая цена 317 500 ₸.", src("AplTech Axis", "axis_cam")),
    Item(33, "Axis S3008 Mk II, 4 ТБ", "шт.", 1, 1.50, 0.792800, "Завышено", "Высокая", "Zhedelis публикует 792 800 ₸ за точный SKU 02765-002, версия 4 ТБ.", src("Zhedelis KZ", "axis_nvr")),
    Item(34, "СКУД HID Signo на одну дверь", "компл.", 1, 0.60, 0.60, "Только КП", "Низкая", "Считыватель стоит около 0,232–0,446 млн ₸, но полный комплект требует контроллер, замок, питание и монтаж.", src("HID Signo KZ", "hid")),
    Item(35, "DJI Mavic 3 Enterprise с RTK-модулем", "компл.", 1, 4.00, 2.412, "Завышено", "Средняя", "Дрон около 1,994 млн ₸ плюс RTK-модуль около 0,418 млн ₸; батареи/кейс уточнить.", [("Mavic 3E", S["mavic"]), ("RTK-модуль", S["mavic_rtk"])]),
    Item(36, "Stereolabs ZED X + Jetson Orin NX + крепление", "компл.", 1, 1.80, 1.80, "Нет публичной цены КЗ", "Низкая", "Точный комплект и carrier board должны быть зафиксированы; ссылка производителя.", src("Stereolabs", "zed")),
    Item(37, "Фотограмметрические мишени и штативы", "компл.", 1, 0.60, 0.60, "Только КП", "Низкая", "Нужны количество, материал и точность маркировки.", []),
    Item(38, "DJI Matrice 350 RTK, Worry-Free Basic Combo", "компл.", 1, 8.63, 7.50, "Умеренно завышено", "Высокая", "Публичная цена готового combo около 7,5 млн ₸.", src("DroneStore KZ", "matrice")),
    Item(39, "DJI Zenmuse L2", "шт.", 1, 9.03, 4.50, "Сильно завышено", "Высокая", "Публичная цена около 4,50 млн ₸.", src("X-Fly KZ", "l2")),
    Item(40, "DJI D-RTK 3", "шт.", 1, 1.50, 1.121000, "Завышено", "Высокая", "Aerostream публикует 1 121 000 ₸; X-Fly — 1 140 370 ₸.", src("Aerostream KZ", "drtk")),
    Item(41, "Дополнительные батареи TB65 и расходники", "компл.", 1, 2.00, 2.00, "Только КП", "Низкая", "Нужны число батарей, зарядная станция и перечень расходников.", []),
    Item(42, "DJI Terra Pro или эквивалент", "лиц.", 1, 2.00, 2.00, "Только КП", "Низкая", "Нужно определить тип и срок лицензии, число устройств и режим обновлений.", src("DJI Terra", "terra")),
    Item(43, "Гидропост OTT netDL 500 с питанием и шкафом IP66", "компл.", 1, 3.00, 3.00, "Только КП", "Низкая", "Проектная сборка; требуется КП с датчиками, телеметрией и монтажом.", src("OTT netDL 500", "ott")),
    Item(44, "OTT RLS 500", "шт.", 1, 3.20, 3.20, "Только КП", "Низкая", "Казахстанская публичная цена не найдена; нужна поставка с поверкой/калибровкой.", src("OTT RLS 500", "rls")),
    Item(45, "Ohmex SonarMite BTX с GNSS", "компл.", 1, 2.50, 2.50, "Только КП", "Низкая", "Нужен точный состав GNSS и трансдьюсера; публичная цена КЗ не найдена.", src("Ohmex", "sonar")),
    Item(46, "YSI ProDSS", "компл.", 1, 4.00, 3.00, "Есть ориентир", "Средняя", "Казахстанский поставщик указывает цену от 3,0 млн ₸; набор датчиков определяет итог.", src("SeaGuard KZ", "ysi")),
    Item(47, "Vaisala WXT536", "шт.", 1, 2.20, 2.22, "Подтверждено", "Высокая", "Публичная цена 2,22 млн ₸.", src("GeoKurs KZ", "vaisala")),
    Item(48, "Teltonika RUTX50", "шт.", 1, 0.35, 0.294279, "Подтверждено", "Высокая", "Для сопоставления взята цена Security.kz 294 279 ₸; Aketo публикует 362 740 ₸.", src("Security.kz", "teltonika")),
    Item(49, "Калибровочные растворы и расходники", "компл.", 1, 1.00, 1.00, "Только КП", "Низкая", "Перечень, срок годности и количество должны быть зафиксированы.", []),
    Item(50, "Полевой монтаж, калибровка и обучение", "усл.", 1, 1.50, 1.50, "Только КП", "Низкая", "Нужны число выездов, специалисты, география и программа обучения.", []),
    Item(51, "Метрологический/сетевой инструмент и запасные части", "компл.", 1, 6.00, 6.00, "Только КП", "Низкая", "Строка слишком агрегирована; разбить на приборы, ЗИП и инструмент.", []),
    Item(52, "Проектирование, интеграция, испытания и документация", "усл.", 1, 4.01, 4.01, "Только КП", "Низкая", "Оценивать по ТЗ, календарному плану и критериям приёмки.", []),
]


# Public offers are kept separately from the analytical line items.  This avoids
# treating a manufacturer's specification page, an out-of-stock card, or a
# component-only price as the market price of a complete procurement line.
# `match` values are intentionally explicit: exact SKU, series/configuration,
# component, analogue, or official specification.
OFFERS = [
    (1, "Event Technology", "8 228 315 ₸", "компонент: RTX PRO 6000 Max-Q 96 ГБ", "под заказ", "https://eventtechnology.kz/kz/p132164017-videokarta-nvidia-quadro.html"),
    (1, "AplTech", "1 964 016 ₸", "компонент: Threadripper PRO 7965WX", "карточка товара", "https://www.apltech.kz/tovar/411704/amd-ryzen-threadripper-pro-7965wx-oem-100-000000885"),
    (1, "GreenPrice", "766 080 ₸", "компонент: ASUS WRX90E-SAGE SE", "карточка товара", "https://greenprice.kz/materinskaja-plata-asus-pro-ws-wrx90e-sage-se-chernyj/"),
    (1, "ITmag", "588 939 ₸/модуль", "компонент: 32 ГБ ECC RDIMM", "карточка товара", "https://itmag.kz/p/120192-samsung-32gb-ddr5-2rx8-5600mhz-ecc-rdimm/"),
    (2, "Orda Electronics", "3 000 000 ₸", "точная модель DGX Spark", "под заказ", "https://orda-electronics.kz/shop/product/nvidia-dgx-spark"),
    (2, "AST-IT", "цена по запросу", "точная модель DGX Spark", "поставщик КЗ", "https://ast-it.kz/kz/shop/nvidia-dgx-spark-kz/"),
    (2, "NVIDIA", "официальная спецификация", "точная модель", "производитель", "https://www.nvidia.com/en-us/products/workstations/dgx-spark/"),
    (4, "A-Lux", "от 5 847 600 ₸", "серия R660; иная конфигурация", "конфигуратор", "https://a-lux.kz/servery/dell-poweredge/r660/"),
    (4, "Server360", "цена по запросу", "серия R660", "поставщик КЗ", "https://server360.kz/catalog/server/dell-poweredge-r660/"),
    (4, "OneIT", "цена по запросу", "R660, восстановленное оборудование", "не сопоставлять с новым", "https://oneit.kz/server-recovery/dell/dell-poweredge-r660/"),
    (5, "DNS Казахстан", "цена на странице", "точно 24 ГБ/1 ТБ", "карточка товара", "https://www.dns-shop.kz/product/d296e1120a1dd582/24-monoblok-apple-imac-m4/"),
    (5, "ASBC Kazakhstan", "цена партнёра", "точная конфигурация Z1K5001DL", "дистрибьютор", "https://catalog.asbck.kz/product/z1k5001dl"),
    (5, "E-Katalog KZ", "сравнение предложений", "линейка iMac 24 M4", "агрегатор", "https://e-katalog.kz/APPLE-IMAC-24---2024.htm"),
    (6, "DNS Казахстан", "цена на странице", "точная конфигурация", "карточка товара", "https://www.dns-shop.kz/product/ae8bb6061c8181bf/156-noutbuk-dell-precision-3591-serebristyj/"),
    (6, "E-Katalog KZ", "около 1 096 540 ₸", "точная конфигурация", "агрегатор", "https://e-katalog.kz/DELL-N104P3591EMEAVP.htm"),
    (6, "CSW Kazakhstan", "цена по запросу", "точная серия/конфигурация", "поставщик КЗ", "https://csw.kz/p122132815-mobilnaya-rabochaya-stantsiya.html"),
    (8, "QNAP Kazakhstan", "цена по запросу", "точная модель", "локальный каталог", "https://www.qnap.kz/catalog/TS-h3087XU-RP/"),
    (8, "QNAP", "официальная спецификация", "точная модель", "производитель", "https://www.qnap.com/en/product/ts-h3087xu-rp"),
    (9, "DNS Казахстан", "цена зависит от города/наличия", "точный SKU ST24000NM002H", "карточка товара", "https://www.dns-shop.kz/product/characteristics/9091efe79a64d582/lff-35-servernyj-hdd-seagate-exos-x24/"),
    (9, "AplTech", "612 313 ₸", "точный SKU ST24000NM002H", "цена с НДС 16%", "https://www.apltech.kz/tovar/374629/seagate-exos-x24-st24000nm002h"),
    (9, "Over-shop", "цена на странице", "точный SKU", "карточка товара", "https://over-shop.kz/catalog/komplektuyushchie_pk/zhestkie_diski_i_ssd/zhestkie_diski_3_5_dlya_pk/59224/"),
    (9, "Sauda24", "цена на странице", "точный SKU", "карточка товара", "https://sauda24.kz/products/zhestkij-disk-seagate-exos-x24-st24000nm002h-24tb-sata3"),
    (10, "DNS Казахстан", "цена на странице", "точный SKU MZ7L33T8HBLT-00A07", "карточка товара", "https://www.dns-shop.kz/product/0a3effe94ebfed20/3840-gb-servernyj-ssd-nakopitel-samsung-pm893-mz7l33t8hblt-00a07/characteristics/"),
    (10, "Over-shop", "1 456 610 ₸ онлайн; 1 322 320 ₸ клубная", "точный SKU", "на складах: 4", "https://over-shop.kz/catalog/servera_i_komplektuyushchie/ssd_dlya_servera/40611/"),
    (10, "Techplaza", "цена на странице", "точный SKU", "карточка товара", "https://techplaza.kz/ssd-disk-samsung-mz7l33t8hblt-00a07/"),
    (10, "Flexcom", "цена на странице", "точная модель PM893 3,84 ТБ", "карточка товара", "https://flexcom.kz/p132509339-samsung-pm893-384tb.html"),
    (11, "AplTech", "729 122 ₸", "точный SKU", "карточка товара", "https://www.apltech.kz/catalog/171/sistemy-hraneniya-dannyh/komplektuyuschie-dlya-sistemy-hraneniya-dannyh-shd/qnap"),
    (11, "QNAP Kazakhstan", "цена по запросу", "точный SKU", "локальный каталог", "https://www.qnap.kz/catalog/qxg-25g2sf-cx6/"),
    (11, "QNAP Store", "цена на странице", "точный SKU; не рынок КЗ", "официальный магазин", "https://store.qnap.com/qxg-25g2sf-cx6.html"),
    (12, "AplTech", "цена по запросу", "серия HPE LTO-9; уточнить внешний SAS SKU", "поставщик КЗ", "https://www.apltech.kz/spravochniki/hpe/tape-drives-and-blades/hpe-storage-rack-mount-kits"),
    (12, "HPE Kazakhstan", "официальная спецификация", "LTO-9 Ultrium 45000", "производитель", "https://www.hpe.com/kz/ru/storage/storeever-tape-storage.html"),
    (13, "Cybershop", "71 057 ₸", "точный Dell 440-BBJU, LTO-9", "остаток 2 шт.", "https://ai.cybershop.kz/catalog/product/440-BBJU/"),
    (13, "AplTech", "цены в каталоге", "LTO-9; проверить бренд и артикул", "каталог КЗ", "https://www.apltech.kz/catalog/221/sistemy-hraneniya-dannyh/lentochnye-nositeli-informatsii"),
    (13, "Alfa Kyzylorda", "цены в каталоге", "категория картриджей", "каталог КЗ", "https://kyzylorda.alfa.kz/other/storage/kartridzh"),
    (15, "NAG Kazakhstan", "830 997 ₸", "точная модель", "в наличии: 3", "https://shop.nag.kz/catalog/00001.kommutatory/mikrotik"),
    (15, "NNCom", "цена на странице", "точная модель", "карточка товара", "https://nncom.kz/mikrotik/gotovye-resheniya/ethernet-routery/mikrotik-crs518-16xs-2xq-rm"),
    (15, "Sauda24", "цена на странице", "точная модель", "карточка товара", "https://www.sauda24.kz/products/kommutator-mikrotik-crs518-16xs-2xq-rm-crs518-16xs-2xq-rm"),
    (15, "DNS Казахстан", "наличие/цена на странице", "точная модель", "карточка товара", "https://www.dns-shop.kz/product/opinion/67f3513f60c4ed20/kommutator-mikrotik-crs518-16xs-2xq-rm/"),
    (16, "NAG Kazakhstan", "393 344 ₸ в текущем каталоге", "точная модель", "в наличии: 1", "https://shop.nag.kz/catalog/00001.kommutatory/mikrotik"),
    (16, "Digital Flow", "цена на странице", "точная модель", "карточка товара", "https://digital-flow.kz/product/kommutator-mikrotik-crs504-4xq-in/"),
    (16, "WiFi.kz", "цена на странице", "точная модель", "карточка товара", "https://wifi.kz/catalog/l3-kommutatory/kommutator-mikrotik-crs504-4xq-in/"),
    (16, "OMA", "цена на странице", "точная модель", "карточка товара", "https://oma.kz/catalog/ecc_kompyutery/ecc_setevoye_oborudovanie/kommutatory-i-marshrutizatory/KM2145818.html"),
    (17, "Bien / Alfa", "3 804 354 ₸", "только аппарат FG-120G, без 3-летнего UTP", "заказать", "https://alfa.kz/network/wireless/all/fortinet/8599001"),
    (17, "MegaNetwork", "2 507 656 ₸", "только аппарат FG-120G", "нет в наличии", "https://meganetwork.kz/index.php?manufacturer_id=937117&route=product%2Fmanufacturer%2Finfo"),
    (17, "Sauda24", "цена по запросу", "bundle на 1 год, не 3 года", "нет в наличии", "https://sauda24.kz/products/programmnoe-obespechenie-fortinet-fortigate-120g-fg-120g-bdl-950-12"),
    (17, "Zhedelis", "цена по запросу", "аппарат FG-120G", "под заказ", "https://zhedelis.kz/p128428569-mezhsetevoj-ekran-fortinet.html"),
    (18, "E-Katalog KZ", "670 234 ₸", "точная модель", "помечена как устаревшая", "https://e-katalog.kz/ua/CISCO-CBS350-24P-4G.htm"),
    (18, "Alfa", "цена/наличие на странице", "линейка Cisco; проверить exact SKU", "каталог КЗ", "https://alfa.kz/network/switches/cisco"),
    (21, "Yubico", "цена на странице производителя", "точная модель; не рынок КЗ", "официальный магазин", "https://www.yubico.com/product/yubihsm-2/"),
    (21, "Yubico partners", "цена по запросу", "поиск авторизованного поставщика", "официальный каталог", "https://www.yubico.com/support/shipping-and-buying-information/resellers/"),
    (22, "CTech", "840 110 ₸", "точный SKU AR3100", "нет в наличии", "https://ctech.kz/p83514416-apc-ar3100-shkaf.html"),
    (22, "ALSI", "цена по запросу", "точный SKU AR3100", "карточка товара", "https://alsi.kz/catalog/servery/stoyka-apcar3100-netshelter-sx-with-sides-black42-u1070-mm1991-mm600-mm-ar3100/"),
    (23, "AplTech", "794 192 ₸", "AP8853; выбранный точный аналог Metered PDU", "в наличии", "https://www.apltech.kz/catalog/152/bespereboinoe-pitanie/setevye-filtry/apc"),
    (23, "Alianza", "1 015 210,74 ₸", "AP8853", "в наличии", "https://alianza.kz/blok-raspredeleniya-pitaniya-apc-ap8853/"),
    (23, "Schneider Electric", "официальная спецификация", "AP8853", "производитель", "https://www.apc.com/us/en/product/AP8853/"),
    (24, "AplTech", "около 1,89 млн ₸", "GXT5 10 кВА; уточнить SKU", "каталог КЗ", "https://www.apltech.kz/catalog/24/bespereboinoe-pitanie/istochniki-bespereboinogo-pitaniya-ibp-ups/vertiv"),
    (24, "Alfa", "цена на странице", "Vertiv GXT5 10 кВА", "карточка товара", "https://alfa.kz/peripherals/ups/ibp/vertiv/7719541"),
    (24, "ITSCom", "цена на странице", "Vertiv GXT5 10 кВА", "карточка товара", "https://itscom.kz/p95908100-istochnik-besperebojnogo-pitaniya.html"),
    (29, "AplTech", "цена по запросу", "точный NBRK0250; снят с производства", "в наличии", "https://www.apltech.kz/tovar/25815/apc-stoechnoe-ustroistvo-monitoringa-netbotz-250-nbrk0250"),
    (29, "EnjoyIT", "цена по запросу", "точный NBRK0250", "остаток 2", "https://enjoyit.kz/products/setevoe-i-servernoe-oborudovanie-sxd/aktivnoe-setevoe/aksessuary-i-krepezh/datchiki-i-sistemy-monitoringa/monitoring-okruzhayushchey-sredy-i-bezopasnosti/datchiki-temperatury-i-vlazhnosti/apc-netbotz-rack-monitor-250-nbrk0250"),
    (29, "Schneider Electric KZ", "официальная карточка", "NBRK0250; рекомендована замена NBRK0250A", "производитель", "https://www.se.com/kz/ru/product/NBRK0250/"),
    (32, "Zhedelis", "331 500 ₸", "точный SKU 02832-001", "под заказ", "https://zhedelis.kz/p122607540-kupolnaya-kamera-axis.html"),
    (32, "AXIS", "официальная спецификация", "точная модель", "производитель", "https://www.axis.com/products/axis-m3086-v"),
    (33, "Zhedelis", "792 800 ₸", "точный SKU 02765-002, 4 ТБ", "в наличии", "https://zhedelis.kz/p122565362-videoregistrator-axis-s3008.html"),
    (33, "E-Katalog KZ", "680 300 ₸", "точная модель 4 ТБ; помечена устаревшей", "агрегатор", "https://e-katalog.kz/ua/AXIS-S3008-MK-II-4-TB.htm"),
    (33, "AXIS", "официальная спецификация", "точная модель", "производитель", "https://www.axis.com/products/axis-s3008-mk-ii"),
    (34, "E-Katalog KZ", "цены на считыватели", "HID Signo, не полный однодверный комплект", "агрегатор", "https://e-katalog.kz/list/612/hid/"),
    (34, "Smart Security", "цена по запросу", "локальный дистрибьютор HID", "поставщик КЗ", "https://smartsecurity.kz/info/news/hid_global_distrib/"),
    (35, "Drone.Aero", "цена на странице", "Mavic 3 Enterprise", "официальный дилер КЗ", "https://drone.aero/product/mavic-3-enterprise/"),
    (35, "Mavic.kz", "цена на странице", "Mavic 3 Enterprise", "карточка товара", "https://mavic.kz/product/kvadrokopter-dji-mavic-3-enterprise/"),
    (35, "ASPDF", "цена на странице", "Mavic 3 Enterprise", "карточка товара", "https://aspdf.kz/product/dron-dji-mavic-3-enterprise-5444"),
    (35, "Drone.kz", "около 417 800 ₸", "отдельный RTK-модуль", "карточка товара", "https://drone.kz/product/modul-dji-mavic-3-enterprise-rtk-module/"),
    (36, "Stereolabs", "цена на странице", "ZED X Starter Kit; без полного Jetson-комплекта", "производитель", "https://www.stereolabs.com/store/products/zed-x-starter-kit"),
    (36, "NVIDIA", "официальная спецификация", "Jetson Orin NX; без локальной цены", "производитель", "https://www.nvidia.com/en-us/autonomous-machines/embedded-systems/jetson-orin/"),
    (38, "DroneStore KZ", "7 500 000 ₸", "точный Worry-Free Basic Combo", "карточка товара", "https://dronestore.kz/product/matrice-350-rtk-worry-free-basic-combo/"),
    (38, "X-Fly", "цена на странице", "Matrice 350 RTK; проверить комплект", "карточка товара", "https://x-fly.kz/katalog/item/dron_dji_matrice_350_rtk/"),
    (38, "Matrice.kz", "цена по запросу", "Matrice 350 RTK", "поставщик КЗ", "https://matrice.kz/matrice-350-rtk/"),
    (39, "X-Fly", "около 4 499 649 ₸", "Zenmuse L2; проверить гарантийный пакет", "карточка товара", "https://x-fly.kz/katalog/item/lidar_dji_zenmuse_l2/"),
    (39, "Aerostream", "6 218 000 ₸", "Zenmuse L2", "карточка товара", "https://aerostream.kz/ru/product-category/kvadrokoptery/dji-matrice-350-rtk/"),
    (39, "Drone.kz", "цена на странице", "Worry-Free Plus Combo", "другая комплектация", "https://drone.kz/product/lidar-dji-zenmuse-l2-worry-free-plus-combo/"),
    (39, "drone.com.kz", "цена по запросу", "Zenmuse L2", "официальный дистрибьютор", "https://www.drone.com.kz/products/poleznaya_nagruzka/lidar_dji_zenmuse_l2/"),
    (40, "Aerostream", "1 121 000 ₸", "точная модель D-RTK 3", "карточка товара", "https://aerostream.kz/ru/shop/%D0%BC%D0%BD%D0%BE%D0%B3%D0%BE%D1%84%D1%83%D0%BD%D0%BA%D1%86%D0%B8%D0%BE%D0%BD%D0%B0%D0%BB%D1%8C%D0%BD%D0%B0%D1%8F-%D1%81%D1%82%D0%B0%D0%BD%D1%86%D0%B8%D1%8F-dji-d-rtk-3/"),
    (40, "X-Fly", "1 140 370 ₸", "точная модель", "карточка товара", "https://x-fly.kz/katalog/item/mnogofunktsionalnaya_stantsiya_d_rtk_3/"),
    (40, "Drone.kz", "цена на странице", "точная модель", "карточка товара", "https://drone.kz/product/mnogofunktsionalnaya-stantsiya-dji-d-rtk-3/"),
    (40, "Mavic.kz", "цена на странице", "точная модель", "карточка товара", "https://mavic.kz/product/mobilnaja-stancija-dji-d-rtk-3/"),
    (41, "Asia Trade Systems", "340 000 ₸/TB65; 643 000 ₸/BS65", "компоненты, количество в строке не задано", "под заказ", "https://asia-shop.kz/g9371569-komplektuyuschie-dlya-drona"),
    (41, "Aerostream", "572 000 ₸/TB65; 855 000 ₸/BS65", "компоненты, количество не задано", "карточки товара", "https://aerostream.kz/ru/product-category/kvadrokoptery/dji-matrice-350-rtk/"),
    (42, "DJI Enterprise", "цена по запросу", "DJI Terra; срок/тип лицензии не задан", "производитель", "https://enterprise.dji.com/dji-terra"),
    (42, "X-Fly", "цена по запросу", "локальный DJI Enterprise поставщик", "поставщик КЗ", "https://x-fly.kz/"),
    (43, "OTT HydroMet", "цена по запросу", "точная модель netDL 500", "производитель", "https://www.ott.com/products/water-level-1/ott-netdl-500-data-logger-4/"),
    (43, "Hach/OTT contacts", "цена по запросу", "поиск регионального поставщика", "официальный контакт", "https://www.ott.com/contact/"),
    (44, "OTT HydroMet", "цена по запросу", "точная модель RLS 500", "производитель", "https://www.ott.com/products/water-level-1/ott-rls-500-radar-level-sensor-7/"),
    (44, "Hach/OTT contacts", "цена по запросу", "поиск регионального поставщика", "официальный контакт", "https://www.ott.com/contact/"),
    (45, "Kordil", "цена по запросу", "дистрибьютор Ohmex", "международный поставщик", "https://kordil.com/distributorships/ohmex"),
    (45, "Ohmex", "цена по запросу", "точная линейка SonarMite", "производитель", "https://www.ohmex.com/sonarmite.html"),
    (46, "SeaGuard Kazakhstan", "от 3 000 000 ₸", "YSI ProDSS; итог зависит от зонда и датчиков", "поставщик КЗ", "https://seaguardgroup.kz/p114092407-mnogoparametricheskij-tsifrovoj-izmeritel.html"),
    (46, "YSI", "официальная спецификация", "точная линейка ProDSS", "производитель", "https://www.ysi.com/prodss"),
    (47, "GeoKurs", "2 220 000 ₸", "WXT536-MON", "под заказ", "https://geokurs-online.kz/catalog/aksessuary/aksessuary_raznoe/16534/"),
    (47, "Inlight", "цена по запросу", "WXT536", "в наличии: 1", "https://inlight.kz/vaisala"),
    (47, "Vaisala", "официальная спецификация", "WXT536", "производитель", "https://www.vaisala.com/en/products/weather-environmental-sensors/weather-transmitter-wxt530-series"),
    (48, "Security.kz", "294 279 ₸", "точная модель RUTX50", "наличие/цену уточнить", "https://www.security.kz/ru/catalog/marshrutizatory/rutx50-teltonika-promyshlennyy-5g-marshrutizator"),
    (48, "Aketo", "362 740 ₸", "точная модель", "остаток 1 шт.", "https://aketo.kz/teltonika/product/rutx50"),
    (48, "SmartNetwork", "цена на странице", "точная модель", "карточка товара", "https://smartnetwork.kz/p132637783-teltonika-rutx50.html"),
    (48, "IBWin", "цена на странице", "точная модель", "карточка товара", "https://ibwin.kz/teltonika-rutx50000000"),
]

# Exact public comparison is permitted only when the procurement line and the
# public offer are sufficiently aligned. Other lines stay blank in totals.
EXACT_COMPARABLE = {2, 6, 9, 10, 11, 13, 15, 16, 18, 22, 32, 33, 38, 40, 47, 48}
PARTIAL_ONLY = {1, 4, 5, 8, 12, 17, 21, 23, 24, 29, 34, 35, 36, 39, 41, 42, 43, 44, 45, 46}

for item in ITEMS:
    item.sources = [(f"{seller}: {price}", url) for no, seller, price, _match, _availability, url in OFFERS if no == item.no]


ARCH_CHECKS = [
    ("NAS: отсеки и интерфейсы", "24 HDD SATA 3,5″ и 4 SSD SATA 2,5″ физически укладываются в 24 отсека 3,5″ и 6 отсеков 2,5″ TS-h3087XU-RP.", "УСЛОВНО ПОДТВЕРЖДЕНО", "До заказа получить выгрузку QNAP Compatibility List именно для ST24000NM002H и MZ7L33T8HBLT-00A07. Совпадение SATA/форм-фактора не заменяет сертификацию QNAP."),
    ("NAS: 25GbE", "QNAP указывает QXG-25G2SF-CX6 как опциональный аксессуар TS-h3087XU-RP; карта требует свободный PCIe Gen4 x8 и SFP28 DAC либо оптические модули.", "ПОДТВЕРЖДЕНО", "Зафиксировать номер слота, два одинаковых SFP28-тракта, MTU и схему LACP/разнесения по коммутаторам."),
    ("NAS: отказоустойчивость", "Один TS-h3087XU-RP имеет два БП, но остаётся одним контроллером/шасси. QNAP описывает HA только как кластер из двух TS-h3087XU-RP.", "КРИТИЧЕСКИЙ РАЗРЫВ", "Если требуется автоматическое переключение хранения, заложить второй одинаковый NAS, диски, сетевые порты и лицензируемую/поддерживаемую HA-конфигурацию. Два БП не равны HA хранения."),
    ("Ёмкость хранения", "576 ТБ — только raw-ёмкость 24×24 ТБ. Полезная ёмкость зависит от RAIDZ/RAID, hot spare, метаданных, snapshots и свободного места. QNAP указывает максимум пула 308 ТБ для QTS и 5 ПБ для QuTS hero.", "КРИТИЧЕСКОЕ УСЛОВИЕ", "Использовать QuTS hero; утвердить vdev/RAID-схему, число hot spare, целевой процент свободного места, объём snapshots и тест восстановления. Не публиковать raw как usable."),
    ("LTO-9 SAS", "Внешний HPE LTO-9 SAS требует внешний SAS-порт через поддерживаемый HBA. В 52 строках отдельный SAS HBA и точный внешний SAS-кабель отсутствуют.", "КРИТИЧЕСКИЙ РАЗРЫВ", "Добавить поддерживаемый HBA, кабель, сервер-хост, драйвер, backup software и тест записи/восстановления. Напрямую из Ethernet-порта NAS LTO-SAS не подключается."),
    ("Ёмкость backup", "20 картриджей LTO-9 дают 360 ТБ native. Этого недостаточно, чтобы без расчёта гарантировать хотя бы одну полную копию и поколения retention для массива 576 ТБ raw.", "КРИТИЧЕСКИЙ РАЗРЫВ", "Рассчитать фактический protected dataset, full/incremental политику, число поколений, off-site набор и запас картриджей; сжатие не считать гарантированной ёмкостью."),
    ("DGX Spark и 100/200GbE", "DGX Spark имеет два QSFP-порта ConnectX-7 до 200 Гбит/с. CRS504/CRS518 предоставляют 100GbE QSFP28, поэтому 200GbE автоматически не получается.", "ТРЕБУЕТ СТЕНДА", "Зафиксировать режим 100GbE либо прямой 200GbE Spark-to-Spark, точные одобренные DAC/AOC, breakout, FEC и RoCE. Общая строка «25/100GbE kit» недостаточна."),
    ("Сетевая отказоустойчивость", "Один CRS518, один CRS504 и один FortiGate образуют единичные точки отказа. Двойные порты серверов не создают две независимые фабрики без парных коммутаторов.", "КРИТИЧЕСКИЙ РАЗРЫВ", "Нарисовать L1/L2-схему, таблицу портов и кабелей; для HA предусмотреть пары коммутаторов/межсетевых экранов, MLAG/кластер и разнесённое питание."),
    ("Питание A/B", "Два metered PDU за одним UPS не являются двумя независимыми вводами. AP8853 рассчитан на 7,4 кВт; GXT5 10 кВА — на 10 кВт для конкретной модели.", "КРИТИЧЕСКИЙ РАЗРЫВ", "Составить однолинейную схему: вводы, ATS, UPS, байпас, PDU A/B и распределение двух БП каждого устройства. Проверить пик, пусковые токи и автономию."),
    ("Охлаждение", "Два блока по 12,5 кВт являются N+1 только если один блок покрывает полную расчётную тепловую нагрузку в худшем режиме.", "ТРЕБУЕТ РАСЧЁТА", "Составить тепловой баланс по паспортному максимальному потреблению, учесть ИБП, батареи, наружную температуру и режим отказа одного кондиционера."),
    ("GPU-станция", "Цена в реестре GPU относится к RTX PRO 6000 Blackwell Max-Q. Сметная строка не фиксирует Max-Q или Workstation Edition; у вариантов различаются мощность, охлаждение и цена.", "КРИТИЧЕСКАЯ НЕОПРЕДЕЛЁННОСТЬ", "Зафиксировать точный GPU SKU, TGP, габариты, БП, корпус, 25GbE NIC, число SSD и совместимость всех восьми RDIMM до запроса КП."),
    ("Видеонаблюдение", "Четыре AXIS M3086-V потребляют максимум 16,8 Вт суммарно; AXIS S3008 Mk II поддерживает до 8 устройств и PoE-бюджет 124 Вт.", "ПОДТВЕРЖДЕНО", "Проверить только срок хранения видео, итоговый битрейт, требуемую версию диска 4 ТБ и сетевую сегментацию."),
]

ARCH_SOURCES = [
    ("QNAP TS-h3087XU-RP: отсеки, PCIe, питание", "https://www.qnap.com/en-us/product/ts-h3087xu-rp/specs/software"),
    ("QNAP TS-h3087XU-RP: dual-NAS HA", "https://www.qnap.com/en-us/product/ts-h3087xu-rp"),
    ("QNAP: Compatibility List", "https://www.qnap.com/en-uk/compatibility/"),
    ("QNAP: пределы QTS и QuTS hero", "https://www.qnap.com/en-us/how-to/faq/article/what-are-the-maximum-storage-capacities-and-limits-for-qnap-nas-operating-systems"),
    ("QNAP QXG-25G2SF-CX6", "https://www.qnap.com/en-uk/product/qxg-25g2sf-cx6"),
    ("HPE: требования к внешнему SAS LTO", "https://cdn.support.hpe.com/hpesc/public/docDisplay?docId=sd00001231en_us&docLocale=en_US&page=GUID-6D019C22-DF34-4030-8D93-53025BE1973E.html"),
    ("NVIDIA DGX Spark: ConnectX-7 и кабели", "https://docs.nvidia.com/dgx/dgx-spark/spark-clustering.html"),
    ("MikroTik CRS518: 16×25G и 2×100G", "https://cdn.mikrotik.com/web-assets/product_files/CRS518-16XS-2XQ-RM_220739.pdf"),
    ("Vertiv GXT5 10 кВА: 10 кВт", "https://www.vertiv.com/globalassets/shared/vertiv-gxt5-brochure-en.pdf"),
    ("APC AP8853: 7,4 кВт, 32 A, 230 V", "https://www.se.com/in/en/product/AP8853/"),
    ("AXIS M3086-V: максимум 4,2 Вт", "https://www.axis.com/dam/public/d7/7f/4f/datasheet-axis-m3086-v-dome-camera-en-US-417640.pdf"),
    ("AXIS S3008 Mk II: 8 устройств, PoE 124 Вт", "https://help.axis.com/en-us/axis-s3008-mk-ii"),
]


EXTRA_700 = [
    ("Дополнительный QNAP TS-h3087XU-RP", 1, 7.00, 7.00),
    ("Дополнительные Seagate Exos X24 24 ТБ", 24, 0.45, 0.592),
    ("Дополнительные Samsung PM893 3,84 ТБ", 4, 0.45, 1.329),
    ("Дополнительный QNAP QXG-25G2SF-CX6", 1, 0.80, 0.729),
    ("Дополнительные GPU-станции", 2, 12.00, 17.50),
    ("Дополнительные DGX Spark", 2, 3.10, 3.00),
    ("Дополнительные Dell PowerEdge R660", 2, 5.00, 6.50),
    ("Online UPS 20 кВА", 1, 11.00, 11.00),
    ("Батарейные модули UPS 20 кВА", 1, 5.00, 5.00),
    ("Дополнительные кондиционеры около 12,5 кВт", 2, 4.00, 4.00),
    ("Интеграция и резерв приёмки", 1, 6.30, 6.30),
]


def fmt_m(v: float) -> str:
    return f"{v:,.3f}".replace(",", " ").replace(".", ",")


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_cell_margins(cell, top=70, start=70, bottom=70, end=70) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def keep_table_row_together(row, repeat_header=False) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    cant_split = OxmlElement("w:cantSplit")
    tr_pr.append(cant_split)
    if repeat_header:
        tbl_header = OxmlElement("w:tblHeader")
        tbl_header.set(qn("w:val"), "true")
        tr_pr.append(tbl_header)


def font_run(run, size=12, bold=False, color="000000"):
    run.font.name = "Times New Roman"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def add_hyperlink(paragraph, text: str, url: str):
    part = paragraph.part
    rid = part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rid)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "000000")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:ascii"), "Times New Roman")
    rfonts.set(qn("w:hAnsi"), "Times New Roman")
    rfonts.set(qn("w:eastAsia"), "Times New Roman")
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), "20")
    rpr.extend([rfonts, color, underline, size])
    run.append(rpr)
    text_node = OxmlElement("w:t")
    text_node.text = text
    run.append(text_node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def configure_document(doc: Document) -> None:
    sec = doc.sections[0]
    sec.top_margin = Cm(2)
    sec.bottom_margin = Cm(2)
    sec.left_margin = Cm(2.2)
    sec.right_margin = Cm(1.7)
    for style_name in ["Normal", "Body Text"]:
        st = doc.styles[style_name]
        st.font.name = "Times New Roman"
        st._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        st.font.size = Pt(12)
        st.paragraph_format.space_before = Pt(0)
        st.paragraph_format.space_after = Pt(0)
        st.paragraph_format.line_spacing = 1.15
    for level in (1, 2, 3):
        st = doc.styles[f"Heading {level}"]
        st.font.name = "Times New Roman"
        st._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        st.font.size = Pt(14 if level == 1 else 12)
        st.font.bold = True
        st.font.color.rgb = RGBColor(0, 0, 0)
        st.paragraph_format.space_before = Pt(6)
        st.paragraph_format.space_after = Pt(12 if level == 1 else 6)


def add_p(doc, text="", bold_prefix: str | None = None, align=None):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.15
    if align is not None:
        p.alignment = align
    if bold_prefix and text.startswith(bold_prefix):
        r = p.add_run(bold_prefix)
        font_run(r, 12, True)
        r = p.add_run(text[len(bold_prefix):])
        font_run(r)
    else:
        r = p.add_run(text)
        font_run(r)
    return p


def add_bullets(doc, values: Iterable[str]):
    for value in values:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        font_run(p.add_run(value), 12)


def add_table(doc, headers, rows, widths=None, font_size=9):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = False
    keep_table_row_together(table.rows[0], repeat_header=True)
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        set_cell_shading(cell, "D9D9D9")
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        font_run(p.add_run(str(h)), font_size, True)
        if widths:
            cell.width = Cm(widths[i])
    for row in rows:
        cells = table.add_row().cells
        keep_table_row_together(table.rows[-1])
        for i, value in enumerate(row):
            cell = cells[i]
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if i in (0, 1) else WD_ALIGN_PARAGRAPH.CENTER
            font_run(p.add_run(str(value)), font_size)
            if widths:
                cell.width = Cm(widths[i])
    return table


def variant_results():
    base_planned = sum(x.planned_total for x in ITEMS)
    extra_planned = sum(q * p for _, q, p, _ in EXTRA_700)
    return [
        (200, base_planned, base_planned * 1.10),
        (400, base_planned * 2, base_planned * 2 * 1.10),
        (700, base_planned * 3 + extra_planned, (base_planned * 3 + extra_planned) * 1.10),
        (1000, 909.09, 909.09 * 1.10),
    ]


def build_chart():
    labels = ["Точное\nсопоставление", "Частичное\nсопоставление", "Требует ТЗ/КП"]
    values = [len(EXACT_COMPARABLE), len(PARTIAL_ONLY), len(ITEMS) - len(EXACT_COMPARABLE) - len(PARTIAL_ONLY)]
    fig, ax = plt.subplots(figsize=(10.5, 4.8), dpi=180)
    bars = ax.bar(labels, values, color=["#2f2f2f", "#8a8a8a", "#d9d9d9"], edgecolor="black")
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 0.4, str(value), ha="center", va="bottom", fontsize=10)
    ax.set_ylabel("Количество строк базового модуля")
    ax.set_title("Полнота открытой ценовой проверки")
    ax.set_ylim(0, max(values) + 4)
    ax.grid(axis="y", linestyle=":", color="#777777", alpha=0.5)
    fig.tight_layout()
    fig.savefig(CHART_PATH, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def build_docx():
    results = variant_results()
    build_chart()
    doc = Document()
    configure_document(doc)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(70)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font_run(p.add_run("АНАЛИТИЧЕСКАЯ ПРОВЕРКА БЮДЖЕТОВ AI-SU"), 16, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font_run(p.add_run("Варианты 200, 400, 700 млн и 1 млрд тенге"), 14, True)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font_run(p.add_run("Проверка по открытому рынку Республики Казахстан"), 14, True)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(100)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font_run(p.add_run("Дата среза: 22 октября 2026 года"), 12)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    font_run(p.add_run("Цены указаны с учётом опубликованных условий продавцов; перед закупкой обязательны коммерческие предложения."), 11)
    doc.add_page_break()

    doc.add_heading("1. РЕЗЮМЕ ДЛЯ ВЫБОРА", level=1)
    add_p(doc, "Полную рыночную стоимость ни одного из четырёх вариантов по открытым страницам подтвердить нельзя. Из 52 строк базового модуля только 16 допускают прямое сопоставление с публичным предложением точной модели или достаточно близкой фиксированной комплектации. Для 20 строк доступны лишь компоненты, другая комплектация, карточка без цены либо официальный каталог; ещё 16 строк не имеют артикула и требуют технического задания и коммерческого предложения.")
    add_p(doc, "Поэтому в настоящем документе не рассчитывается фиктивный «рыночный итог». В строках без сопоставимого предложения исходная сметная цена не подменяется рыночной. Такой подход позволяет точно отделить установленный факт от предположения.")
    add_p(doc, "Рекомендация: из четырёх вариантов 400 млн ₸ создаёт лучшую исходную базу для производственного контура, поскольку включает два модуля. Однако простое удвоение состава ещё не образует отказоустойчивую систему: требуются поддерживаемый dual-NAS HA, две независимые сетевые фабрики и питание A/B. Это рекомендация по направлению доработки, а не подтверждение цены или готовности. Вариант 200 млн ₸ допустим только как пилот; 700 млн и 1 млрд ₸ требуют проекта площадок и обоснования масштаба.", bold_prefix="Рекомендация: ")

    summary_rows = []
    for budget, planned_direct, exact_total in results:
        deviation = exact_total - budget
        summary_rows.append(["1 млрд" if budget == 1000 else f"{budget} млн", fmt_m(planned_direct), fmt_m(planned_direct * 0.10), fmt_m(exact_total), f"{deviation:+.3f}".replace(".", ","), "Рыночный итог не подтверждён"])
    add_table(doc, ["Вариант", "Прямые затраты", "Резерв 10%", "Точный итог документа", "Отклонение", "Статус проверки рынка"], summary_rows, [2.0, 2.8, 2.5, 3.0, 2.2, 5.3], 8)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(CHART_PATH), width=Cm(16.5))
    add_p(doc, "Рисунок 1. Полнота открытой ценовой проверки 52 строк базового модуля.", align=WD_ALIGN_PARAGRAPH.CENTER)

    doc.add_heading("2. ЧТО ОБНАРУЖЕНО", level=1)
    key_rows = [
        ["GPU-станция", "12,000", "15,670 только за GPU, CPU, плату и 8 модулей RAM", "Нижняя граница; полная станция не оценена"],
        ["Seagate Exos X24 24 ТБ", "0,450", "0,579–0,646", "Точный SKU; смета ниже открытых цен"],
        ["Samsung PM893 3,84 ТБ", "0,450", "1,12–1,46", "Точный SKU; смета существенно ниже"],
        ["Dell Precision 3591", "0,650", "около 1,097", "Сопоставимая конфигурация"],
        ["MikroTik CRS518", "1,500", "0,804–0,888", "Точная модель; в смете есть запас"],
        ["APC Metered PDU", "0,700", "0,794–1,015 для AP8853", "Ориентир; исходный SKU не задан"],
        ["FortiGate 120G", "4,000", "2,508–3,804 только аппарат", "Нельзя сравнить с 3-летним UTP bundle"],
        ["DJI Zenmuse L2", "9,030", "4,500–6,218 в разных комплектациях", "Сверить Worry-Free и гарантию"],
    ]
    add_table(doc, ["Позиция", "Смета, млн ₸/ед.", "Наблюдение открытого рынка КЗ", "Корректная трактовка"], key_rows, [4.4, 2.4, 5.7, 4.0], 9)
    add_bullets(doc, [
        "Главный риск — GPU-станции: четыре обязательных группы компонентов уже дают 15,670 млн ₸. Это не цена готовой станции и не включает SSD, корпус, БП, охлаждение, 25GbE, сборку и гарантию.",
        "Хранилище недооценено сразу по HDD и SSD; у SSD расхождение особенно существенно.",
        "Часть сетевого и DJI-оборудования имеет открытые цены ниже сметы, но экономию можно признать только после унификации комплектации и условий поставки.",
        "Публичная цена без проверки наличия, НДС, гарантии, поставки и точного артикула не считается подтверждённой закупочной стоимостью.",
        "Композитные строки — кабели, питание, кондиционирование, АВР, пожаротушение, монтаж и обучение — должны быть декомпозированы до объявления закупки.",
    ])

    doc.add_heading("3. ИНЖЕНЕРНАЯ ПРОВЕРКА СОВМЕСТИМОСТИ", level=1)
    add_p(doc, "Проверка выполнена отдельно от ценового анализа. Ни наличие товара у продавца, ни совпадение интерфейса не доказывают работоспособность всей системы. Ниже приведены только выводы, опирающиеся на официальные спецификации производителей; неизвестные артикулы и неиспытанные соединения оставлены условиями закупки.")
    add_table(
        doc,
        ["Узел", "Проверенный вывод", "Статус", "Обязательное действие до закупки"],
        ARCH_CHECKS,
        [3.2, 6.1, 3.1, 6.0],
        8,
    )
    add_p(doc, "Критический вывод: исходный базовый модуль не готов к закупке как отказоустойчивая производственная система. В нём отсутствует SAS HBA/кабель для LTO-9, один NAS не обеспечивает HA хранения, один набор коммутаторов и межсетевой экран не образует две независимые фабрики, а два PDU за одним UPS не дают питания A/B. Эти пробелы должны быть устранены в L1/L2-схеме, однолинейной схеме питания и ведомости артикулов до запроса коммерческих предложений.")
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(0)
    font_run(p.add_run("Официальные технические источники:"), 12, True)
    for label, url in ARCH_SOURCES:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        add_hyperlink(p, label, url)

    doc.add_heading("4. АРИФМЕТИЧЕСКАЯ ПРОВЕРКА ИСХОДНОГО ДОКУМЕНТА", level=1)
    arithmetic = [
        ["200 млн", "181,820", "18,182", "200,002", "+0,002 млн ₸ (+2 000 ₸)"],
        ["400 млн", "363,640", "36,364", "400,004", "+0,004 млн ₸ (+4 000 ₸)"],
        ["700 млн", "636,360", "63,636", "699,996", "−0,004 млн ₸ (−4 000 ₸)"],
        ["1 млрд", "909,090", "90,909", "999,999", "−0,001 млн ₸ (−1 000 ₸)"],
    ]
    add_table(doc, ["Вариант", "Прямые затраты", "Резерв 10%", "Точный итог", "Отклонение от номинала"], arithmetic, [2.0, 2.6, 2.3, 2.3, 5.2], 9)
    add_p(doc, "Следовательно, ранее указанная ошибка 10 000 ₸ для варианта 1 млрд ₸ не подтверждается исходным расчётом: точное отклонение составляет 1 000 ₸. В печатной таблице при округлении до двух знаков итог отображается как 1 000,00 млн ₸.")

    doc.add_heading("5. СРАВНЕНИЕ ЧЕТЫРЁХ ВАРИАНТОВ", level=1)
    choice_rows = [
        ["200 млн", "Один базовый модуль; 2 GPU-станции, 2 DGX Spark, 576 ТБ raw", "Пилот или один объект", "Не подтверждён", "Минимальный вход; критические SKU сначала вынести в КП"],
        ["400 млн", "Два полных базовых модуля", "Основа для производственного HA после перепроектирования", "Не подтверждён", "Предпочтительный исходный вариант; сам по себе не даёт dual-fabric и питания A/B"],
        ["700 млн", "Три модуля + усиленный дополнительный блок", "Несколько объектов", "Не подтверждён", "Проверить, не дублирует ли дополнительный блок базовые мощности"],
        ["1 млрд", "Пять одинаковых модулей", "Территориальная сеть", "Не подтверждён", "Нужен проект площадок; механическое умножение ×5 не учитывает оптовые условия"],
    ]
    add_table(doc, ["Бюджет", "Состав", "Рациональная область", "Рынок", "Решение"], choice_rows, [1.6, 4.2, 4.3, 2.2, 5.2], 8)

    doc.add_heading("6. УСЛОВИЯ, ПРИ КОТОРЫХ БЮДЖЕТ МОЖНО ПОДТВЕРДИТЬ", level=1)
    add_bullets(doc, [
        "Зафиксировать артикулы и комплектацию каждой GPU-станции; отдельно указать стандартную или Max-Q версию RTX PRO 6000.",
        "Получить минимум три сопоставимых КП на GPU-станцию, QNAP, Dell R660, FortiGate, LTO-9, UPS/батареи, кондиционирование и гидрометрическое оборудование.",
        "Для каждого КП разделить товар, лицензии, доставку, монтаж, пусконаладку, обучение, гарантию и НДС.",
        "Заменить агрегированные строки кабелей, ЗИП и инструмента на ведомость количества и артикулов.",
        "Сверять цены в день публикации закупки: открытые цены не являются офертой и меняются вместе с курсом, наличием и НДС.",
        "Не использовать экономию по одной строке для скрытого покрытия другой: перераспределение должно быть отражено в новой редакции сметы.",
        "До публикации закупки утвердить L1/L2-схему, схему dual-NAS HA, однолинейную схему питания A/B, тепловой расчёт, RAID/vdev и программу испытаний восстановления.",
    ])

    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    sec.top_margin = Cm(1.2)
    sec.bottom_margin = Cm(1.2)
    sec.left_margin = Cm(1.2)
    sec.right_margin = Cm(1.2)
    doc.add_heading("ПРИЛОЖЕНИЕ А. ПОСТРОЧНЫЙ РЕЕСТР ПРОВЕРКИ", level=1)
    add_p(doc, "Суммы приведены в млн ₸. Рыночная цена и отклонение показаны только для строк с прямым сопоставлением. В остальных строках стоит прочерк: исходная сметная цена не используется как замена рыночной.")
    headers = ["№", "Позиция", "Кол.", "Смета/ед.", "Рынок/ед.", "Δ всего", "Статус", "Источник"]
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = False
    keep_table_row_together(table.rows[0], repeat_header=True)
    widths = [0.7, 8.3, 1.0, 1.7, 1.7, 1.7, 2.6, 4.5]
    for i, h in enumerate(headers):
        c = table.rows[0].cells[i]
        c.width = Cm(widths[i])
        set_cell_shading(c, "D9D9D9")
        set_cell_margins(c, 40, 40, 40, 40)
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        font_run(p.add_run(h), 8, True)
    for item in ITEMS:
        cells = table.add_row().cells
        keep_table_row_together(table.rows[-1])
        is_exact = item.no in EXACT_COMPARABLE
        comparison = "Точное" if is_exact else ("Частичное" if item.no in PARTIAL_ONLY else "Требует ТЗ/КП")
        vals = [item.no, item.name, f"{item.qty:g}", fmt_m(item.planned), fmt_m(item.market) if is_exact else "—", f"{item.delta:+.3f}".replace(".", ",") if is_exact else "—", comparison]
        for i, value in enumerate(vals):
            c = cells[i]
            c.width = Cm(widths[i])
            set_cell_margins(c, 35, 35, 35, 35)
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if i in (1, 6) else WD_ALIGN_PARAGRAPH.CENTER
            font_run(p.add_run(str(value)), 7.5)
        p = cells[7].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        if item.sources:
            for n, (label, url) in enumerate(item.sources):
                if n:
                    font_run(p.add_run("; "), 7.5)
                add_hyperlink(p, label, url)
        else:
            font_run(p.add_run("Коммерческое предложение"), 7.5)

    doc.add_heading("ПРИЛОЖЕНИЕ Б. МЕТОДИКА И ОГРАНИЧЕНИЯ", level=1)
    add_bullets(doc, [
        "Проверялись открытые карточки казахстанских продавцов, агрегаторы рынка и локальные страницы производителей/дистрибьюторов.",
        "Для точной модели приоритет отдавался конкретному артикулу. Если совпадала только серия или часть конфигурации, это отмечено как частичное подтверждение.",
        "Для строк без публичной сопоставимой цены рыночная стоимость не рассчитывалась. Полный итог может быть получен только после сбора коммерческих предложений.",
        "Цены могут включать или не включать доставку, монтаж, расширенную гарантию и НДС. Эти условия должны быть унифицированы в запросе КП.",
        "Варианты 400 млн и 1 млрд механически масштабируют базовый модуль; вариант 700 млн содержит отдельный дополнительный блок. Эффект оптовой скидки в расчёт не заложен.",
    ])

    # Footer with page number field.
    for section_index, section in enumerate(doc.sections):
        footer = section.footer
        if section_index:
            footer.is_linked_to_previous = False
        p = footer.paragraphs[0]
        p.clear()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        font_run(p.add_run("AI-SU — проверка бюджета | "), 9)
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), "PAGE")
        p._p.append(fld)

    doc.save(DOCX_PATH)


def build_xlsx():
    wb = Workbook()
    ws = wb.active
    ws.title = "Реестр 52 позиций"
    headers = ["№", "Позиция", "Ед.", "Кол-во", "Смета/ед., млн ₸", "Смета всего, млн ₸", "Сопоставимая цена/ед., млн ₸", "Сопоставимая цена всего, млн ₸", "Отклонение, млн ₸", "Сопоставимость", "Уверенность", "Комментарий", "Источник 1", "Источник 2", "Источник 3", "Источник 4"]
    ws.append(headers)
    for item in ITEMS:
        links = item.sources + [("", "")] * (4 - len(item.sources))
        exact = item.no in EXACT_COMPARABLE
        comparison = "Точный SKU/сопоставимая конфигурация" if exact else ("Частичное; не включать в итог" if item.no in PARTIAL_ONLY else "Требуется ТЗ и КП")
        ws.append([item.no, item.name, item.unit, item.qty, item.planned, item.planned_total, item.market if exact else None, item.market_total if exact else None, item.delta if exact else None, comparison, item.confidence, item.note] + [label for label, _ in links[:4]])
        row = ws.max_row
        for offset, (_, url) in enumerate(links[:4], start=13):
            if url:
                ws.cell(row, offset).hyperlink = url
                ws.cell(row, offset).style = "Hyperlink"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    widths = [6, 58, 10, 10, 16, 18, 16, 18, 18, 22, 14, 62, 24, 24, 24, 24]
    thin = Side(style="thin", color="B7B7B7")
    for c, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = width
    for cell in ws[1]:
        cell.font = Font(name="Times New Roman", size=11, bold=True)
        cell.fill = PatternFill("solid", fgColor="D9D9D9")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Times New Roman", size=10)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col in range(5, 10):
        for row in range(2, ws.max_row + 1):
            ws.cell(row, col).number_format = '0.000'

    vws = wb.create_sheet("Сравнение 4 вариантов")
    vheaders = ["Вариант, млн ₸", "Исходные прямые", "Резерв 10%", "Точный итог документа", "Отклонение от номинала", "Статус рынка", "Решение"]
    vws.append(vheaders)
    for budget, planned_direct, exact_total in variant_results():
        vws.append([budget, planned_direct, planned_direct * 0.10, exact_total, exact_total - budget, "Не подтверждён: нет цен по всем строкам", "Получить сопоставимые КП"])
    vws.freeze_panes = "A2"
    for c, width in enumerate([18, 20, 22, 24, 26, 20, 34], 1):
        vws.column_dimensions[get_column_letter(c)].width = width
    for cell in vws[1]:
        cell.font = Font(name="Times New Roman", size=11, bold=True)
        cell.fill = PatternFill("solid", fgColor="D9D9D9")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row in vws.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Times New Roman", size=10)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        for cell in row[1:6]:
            cell.number_format = '0.000'

    aws = wb.create_sheet("Совместимость")
    aws.append(["Узел", "Проверенный вывод", "Статус", "Обязательное действие до закупки"])
    for check in ARCH_CHECKS:
        aws.append(list(check))
    aws.append([])
    aws.append(["Официальный технический источник", "Прямая ссылка"])
    source_header_row = aws.max_row
    for label, url in ARCH_SOURCES:
        aws.append([label, url])
        link_cell = aws.cell(aws.max_row, 2)
        link_cell.hyperlink = url
        link_cell.style = "Hyperlink"
    aws.freeze_panes = "A2"
    for c, width in enumerate([34, 90, 28, 90], 1):
        aws.column_dimensions[get_column_letter(c)].width = width
    for row_no, row in enumerate(aws.iter_rows(), 1):
        for cell in row:
            cell.font = Font(name="Times New Roman", size=10, bold=(row_no in (1, source_header_row)))
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            if row_no in (1, source_header_row):
                cell.fill = PatternFill("solid", fgColor="D9D9D9")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    nws = wb.create_sheet("Примечания")
    notes = [
        ["Дата проверки", "22.10.2026"],
        ["Метод", "В сопоставимую цену включены только точные SKU или достаточно близкие фиксированные конфигурации. Компоненты, аналоги и карточки без цены исключены из итогов."],
        ["Ограничение", "Файл не является коммерческим предложением. Наличие, НДС, доставка, гарантия и точный SKU проверяются перед закупкой."],
        ["Рекомендация", "Вариант 400 млн ₸ — только предпочтительная исходная база для производственного контура. Два модуля необходимо перепроектировать в поддерживаемый dual-NAS HA, две сетевые фабрики и питание A/B; цена не подтверждена до получения КП."],
    ]
    for row in notes:
        nws.append(row)
    nws.column_dimensions["A"].width = 24
    nws.column_dimensions["B"].width = 110
    for row in nws.iter_rows():
        for cell in row:
            cell.font = Font(name="Times New Roman", size=11, bold=(cell.column == 1))
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ows = wb.create_sheet("Предложения и ссылки")
    ows.append(["№ строки", "Позиция", "Продавец/источник", "Опубликованная цена", "Совпадение", "Наличие/статус", "Прямая ссылка", "Дата проверки"])
    by_no = {item.no: item.name for item in ITEMS}
    for no, seller, price, match, availability, url in OFFERS:
        ows.append([no, by_no[no], seller, price, match, availability, url, "22.10.2026"])
        cell = ows.cell(ows.max_row, 7)
        cell.hyperlink = url
        cell.style = "Hyperlink"
    ows.freeze_panes = "A2"
    ows.auto_filter.ref = ows.dimensions
    offer_widths = [10, 55, 24, 22, 42, 24, 65, 16]
    for c, width in enumerate(offer_widths, 1):
        ows.column_dimensions[get_column_letter(c)].width = width
    for cell in ows[1]:
        cell.font = Font(name="Times New Roman", size=11, bold=True)
        cell.fill = PatternFill("solid", fgColor="D9D9D9")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row in ows.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Times New Roman", size=10)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)

    wb.save(XLSX_PATH)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    planned = sum(x.planned_total for x in ITEMS)
    assert abs(planned - 181.82) < 1e-9, planned
    assert len(ITEMS) == 52
    build_docx()
    build_xlsx()
    print(DOCX_PATH)
    print(XLSX_PATH)
    for row in variant_results():
        budget, planned_direct, exact_total = row
        print(budget, planned_direct, exact_total, exact_total - budget)


if __name__ == "__main__":
    main()
