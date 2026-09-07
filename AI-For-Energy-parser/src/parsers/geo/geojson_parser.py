import json
from pathlib import Path

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractedValue, SourceLocator, SpatialFeature
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


class GeoJSONParser(BaseParser):
    name = "geojson"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format == AssetFormat.GEOJSON

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        features = data.get("features", []) if isinstance(data, dict) else []
        return ParserInspection(
            parser_name=self.name,
            metadata={"type": data.get("type"), "feature_count": len(features), "crs": data.get("crs")},
        )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        path = Path(asset.stored_path or asset.input_path or "")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
        max_rows = (config or {}).get("max_rows")
        features = data.get("features", [])
        if max_rows is not None:
            features = features[: int(max_rows)]

        original_crs = str(data.get("crs")) if data.get("crs") else None

        for idx, feature in enumerate(features):
            properties = {
                str(key): ExtractedValue(
                    raw_value=value,
                    locator=SourceLocator(asset_id=asset.asset_id, json_path=f"$.features[{idx}].properties.{key}"),
                )
                for key, value in (feature.get("properties") or {}).items()
            }
            doc.spatial_features.append(
                SpatialFeature(
                    geometry=feature.get("geometry") or {},
                    properties=properties,
                    original_crs=original_crs,
                    locator=SourceLocator(asset_id=asset.asset_id, json_path=f"$.features[{idx}]"),
                )
            )
        return doc
