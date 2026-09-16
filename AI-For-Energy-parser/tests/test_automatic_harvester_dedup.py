from src.core.enums import SourceOrigin
from src.ingestion.models import SourceAsset
from src.sources.automatic.harvester import AutomaticHarvester
from src.sources.models import DiscoveredResource
from src.storage.catalog import AssetCatalog


def test_known_source_url_is_skipped_before_download(monkeypatch):
    asset = SourceAsset(
        asset_id="asset_known",
        source_origin=SourceOrigin.AUTO_DOWNLOAD,
        original_filename="daily.pdf",
        source_name="kazhydromet",
        source_url="https://www.kazhydromet.kz/daily.pdf#page=1",
    )
    monkeypatch.setattr(AssetCatalog, "iter_assets", lambda self: iter([asset]))
    harvester = AutomaticHarvester(request_interval_seconds=0)
    monkeypatch.setattr(
        harvester.downloader,
        "download",
        lambda _url: (_ for _ in ()).throw(AssertionError("download must not run")),
    )

    result = harvester.harvest(
        [
            DiscoveredResource(
                url="https://www.kazhydromet.kz/daily.pdf",
                metadata={"connector": "kazhydromet"},
            )
        ]
    )

    assert result[0]["status"] == "already_known"
    assert result[0]["asset_id"] == "asset_known"
