from datetime import date

from src.sources.connectors.kazhydromet_water import ECOLOGY_REGIONS, KazhydrometWaterConnector
from src.sources.models import DiscoveredResource


def test_ecology_all_region_mode_covers_every_national_bulletin_group():
    assert set(ECOLOGY_REGIONS) >= {
        "akmola_astana", "aktobe", "almaty_jetisu", "atyrau",
        "east_kazakhstan_abai", "karaganda_ulytau", "kostanay",
        "kyzylorda", "mangystau", "north_kazakhstan", "pavlodar",
        "shymkent_turkistan", "west_kazakhstan", "zhambyl",
    }
    covered = {
        region
        for group in ECOLOGY_REGIONS.values()
        for region in group["covered_regions"]
    }
    assert covered >= {
        "akmola", "aktobe", "almaty", "atyrau", "abai",
        "east_kazakhstan", "zhambyl", "west_kazakhstan", "karaganda",
        "kostanay", "kyzylorda", "mangystau", "jetisu", "ulytau",
        "pavlodar", "north_kazakhstan", "turkistan",
    }


def test_ecology_parser_filters_region_and_builds_month_period():
    html = """
    <html><body>
      <h3>Январь</h3>
      <div><a href="/uploads/almaty-jan.pdf">г.Алматы, Алматинская область, область Жетісу</a></div>
      <div><a href="/uploads/zhambyl-jan.pdf">Жамбылская область</a></div>
      <h3>Февраль</h3>
      <div><a href="/uploads/almaty-feb.pdf">г.Алматы, Алматинская и Жетісу области</a></div>
    </body></html>
    """
    connector = KazhydrometWaterConnector()
    resources = connector.parse_ecology_html(
        html,
        page_url="https://www.kazhydromet.kz/ru/ecology/example/2026",
        year=2026,
        regions=["almaty_jetisu"],
        start_date=date(2026, 1, 1),
        end_date=date(2026, 2, 28),
    )

    assert len(resources) == 2
    assert {item.publication_date for item in resources} == {
        date(2026, 1, 31),
        date(2026, 2, 28),
    }
    assert all(
        item.metadata["kazhydromet_product"] == "surface_water_quality_monthly"
        for item in resources
    )
    assert all(item.metadata["covered_regions"] == ["almaty", "jetisu"] for item in resources)


def test_coordinate_candidate_extraction_for_kazakhstan_pair():
    html = '<script>var point = [43.234567, 76.987654];</script>'
    rows = KazhydrometWaterConnector._extract_coordinate_candidates(html)
    assert rows
    assert rows[0]["latitude"] == 43.234567
    assert rows[0]["longitude"] == 76.987654


def test_ecology_asset_is_not_claimed_by_legacy_hydrology_adapter():
    from src.core.enums import SourceOrigin
    from src.facts.adapters.kazhydromet import KazhydrometFactAdapter
    from src.ingestion.models import SourceAsset

    ecology = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="ecology.pdf",
        source_name="kazhydromet",
        metadata={
            "discovery_metadata": {
                "kazhydromet_product": "surface_water_quality_monthly",
            }
        },
    )
    legacy = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="hydrology.pdf",
        source_name="kazhydromet",
    )

    adapter = KazhydrometFactAdapter()
    assert adapter.supports(ecology) is False
    assert adapter.supports(legacy) is True


def test_mountain_river_table_uses_hydrology_fact_adapter():
    from src.core.enums import SourceOrigin
    from src.facts.adapters.kazhydromet import KazhydrometFactAdapter
    from src.ingestion.models import SourceAsset

    asset = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="mountain-rivers.docx",
        source_name="kazhydromet",
        metadata={"discovery_metadata": {
            "kazhydromet_product": "mountain_rivers_hydrometeorology",
        }},
    )

    assert KazhydrometFactAdapter().supports(asset) is True


def test_current_mountain_river_wide_table_is_extracted():
    from src.core.enums import SourceOrigin
    from src.domain.kazhydromet.extractor import KazhydrometHydrologyExtractor
    from src.extraction.models import ExtractedDocument, ExtractedTable, ExtractedValue
    from src.ingestion.models import SourceAsset

    headers = [
        "№", "Река", "Пункт", "Опасный уровень, см", "Высота,м",
        "Температура воздуха, С", "column_7", "column_8", "Осадки,мм",
        "column_10", "Уровень воды, см", "column_12", "Расход воды, м3/с",
        "column_14", "column_15", "Изменение уровня за сутки (8 час.), см",
        "Мутность",
    ]
    row = [
        "1", "Киши Алматы", "ГП Мынжилки", "300", "3017", "", "", "6.0",
        "", "", "265", "262", "1.13", "1.64", "0.74", "+1", "*",
    ]
    table = ExtractedTable(
        columns=headers,
        rows=[[ExtractedValue(raw_value=value) for value in row]],
    )
    asset = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="mountain.docx",
        source_name="kazhydromet",
        publication_date=date(2026, 9, 9),
    )
    result = KazhydrometHydrologyExtractor().extract(
        asset, ExtractedDocument(asset_id=asset.asset_id, tables=[table])
    )

    assert len(result.hydrology) == 1
    observation = result.hydrology[0]
    assert observation.station_name == "Киши Алматы — ГП Мынжилки"
    assert observation.water_level_cm == 262
    assert observation.discharge_m3_s == 0.74
    assert observation.water_level_change_cm == 1


def test_mountain_river_wide_table_without_danger_level_is_extracted():
    from src.core.enums import SourceOrigin
    from src.domain.kazhydromet.extractor import KazhydrometHydrologyExtractor
    from src.extraction.models import ExtractedDocument, ExtractedTable, ExtractedValue
    from src.ingestion.models import SourceAsset

    headers = [
        "№", "Река", "Пункт", "Высота,м", "Температура воздуха, С",
        "column_6", "column_7", "Осадки,мм", "column_9",
        "Уровень воды, см", "column_11", "Расход воды, м3/с",
        "column_13", "column_14", "Изменение уровня за сутки (8 час.), см",
        "Мутность",
    ]
    row = [
        "1", "Киши Алматы", "ГП Мынжилки", "3017", "", "", "6.0",
        "", "", "265", "262", "1.13", "1.64", "0.74", "+1", "*",
    ]
    table = ExtractedTable(
        columns=headers,
        rows=[[ExtractedValue(raw_value=value) for value in row]],
    )
    asset = SourceAsset(
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="mountain-without-danger-level.docx",
        source_name="kazhydromet",
        publication_date=date(2026, 6, 18),
    )
    result = KazhydrometHydrologyExtractor().extract(
        asset, ExtractedDocument(asset_id=asset.asset_id, tables=[table])
    )

    assert len(result.hydrology) == 1
    observation = result.hydrology[0]
    assert observation.critical_level_cm is None
    assert observation.water_level_cm == 262
    assert observation.discharge_m3_s == 0.74
    assert observation.water_level_change_cm == 1

def test_ecology_parser_supports_icon_only_download_links():
    html = """
    <html><body>
      <div class="month-title">Январь</div>
      <div class="report-row">
        <span>г.Алматы, Алматинская область, область Жетісу</span>
        <a href="/uploads/files_calendar/100/file/almaty-jan-2026.pdf">
          <img src="/img/download.svg" />
        </a>
        <a href="/uploads/files_calendar/100/file/almaty-jan-2026.pdf">
          <img src="/img/eye-g.svg" />
        </a>
      </div>
      <div class="report-row">
        <span>Жамбылская область</span>
        <a href="/uploads/files_calendar/101/file/zhambyl-jan-2026.pdf">
          <img src="/img/download.svg" />
        </a>
      </div>
      <div class="month-title">Февраль</div>
      <div class="report-row">
        <span>г. Алматы, Алматинская и Жетісу области</span>
        <a href="/uploads/files_calendar/102/file/almaty-feb-2026.pdf">
          <img src="/img/download.svg" />
        </a>
      </div>
    </body></html>
    """

    connector = KazhydrometWaterConnector()
    resources = connector.parse_ecology_html(
        html,
        page_url=(
            "https://www.kazhydromet.kz/ru/ecology/"
            "ezhemesyachnyy-informacionnyy-byulleten-o-sostoyanii-"
            "okruzhayuschey-sredy/2026"
        ),
        year=2026,
        regions=["almaty_jetisu", "zhambyl"],
        start_date=date(2026, 1, 1),
        end_date=date(2026, 2, 28),
    )

    assert len(resources) == 3
    assert {
        item.metadata["region_key"]
        for item in resources
    } == {"almaty_jetisu", "zhambyl"}

    almaty = [
        item
        for item in resources
        if item.metadata["region_key"] == "almaty_jetisu"
    ]
    assert {
        item.publication_date
        for item in almaty
    } == {
        date(2026, 1, 31),
        date(2026, 2, 28),
    }

def test_ecology_quarterly_files_keep_quarter_period():
    html = """
    <html><body>
      <div class="month-title">Июль</div>
      <div class="report-row">
        <span>г.Алматы, Алматинская область, область Жетісу</span>
        <a href="/uploads/calendar/333/kvartal_2_file/report.pdf">
          <img src="/img/download.svg" />
        </a>
      </div>
    </body></html>
    """
    connector = KazhydrometWaterConnector()
    resources = connector.parse_ecology_html(
        html,
        page_url="https://www.kazhydromet.kz/ecology/example/2026",
        year=2026,
        regions=["almaty_jetisu"],
        start_date=date(2026, 1, 1),
        end_date=date(2026, 8, 31),
    )
    assert len(resources) == 1
    item = resources[0]
    assert item.metadata["kazhydromet_product"] == "surface_water_quality_quarterly"
    assert item.metadata["report_quarter"] == 2
    assert item.metadata["period_start"] == "2026-04-01"
    assert item.metadata["period_end"] == "2026-06-30"
    assert item.publication_date == date(2026, 6, 30)


def test_mountain_rivers_keeps_only_original_kazhydromet_documents(monkeypatch):
    connector = KazhydrometWaterConnector()
    discovered = [
        DiscoveredResource(
            url="https://www.kazhydromet.kz/uploads/mountain-2026-09-07.docx",
            publication_date=date(2026, 9, 7),
            suspected_format="docx",
        ),
        DiscoveredResource(
            url="https://view.officeapps.live.com/op/view.aspx?src=mountain.docx",
            publication_date=date(2026, 9, 7),
            suspected_format="html",
        ),
    ]
    monkeypatch.setattr(connector.http, "discover", lambda *args, **kwargs: discovered)

    resources = connector.discover_mountain_rivers(
        start_date=date(2024, 1, 1),
        end_date=date(2026, 9, 7),
    )

    assert [item.url for item in resources] == [discovered[0].url]
    assert resources[0].metadata["kazhydromet_product"] == (
        "mountain_rivers_hydrometeorology"
    )
