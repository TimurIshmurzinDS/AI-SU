import json
from pathlib import Path
from typing import Any

from src.core.enums import AssetFormat
from src.extraction.models import ExtractedDocument, ExtractedValue, RecordGroup, SourceLocator
from src.ingestion.models import SourceAsset
from src.parsers.base import BaseParser, ParserInspection


class JSONParser(BaseParser):
    name = "json"

    def supports(self, asset: SourceAsset) -> bool:
        return asset.detected_format in {AssetFormat.JSON, AssetFormat.JSONL}

    def inspect(self, asset: SourceAsset) -> ParserInspection:
        path = Path(asset.stored_path or asset.input_path or "")
        if asset.detected_format == AssetFormat.JSONL:
            line = next((x for x in path.read_text(encoding="utf-8-sig").splitlines() if x.strip()), "")
            root = json.loads(line) if line else {}
            return ParserInspection(
                parser_name=self.name,
                metadata={"root_type": "jsonl", "first_record_keys": list(root)[:100] if isinstance(root, dict) else []},
            )

        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return ParserInspection(
            parser_name=self.name,
            metadata={
                "root_type": type(data).__name__,
                "top_level_keys": list(data)[:100] if isinstance(data, dict) else [],
            },
        )

    def extract(self, asset: SourceAsset, config: dict | None = None) -> ExtractedDocument:
        path = Path(asset.stored_path or asset.input_path or "")
        doc = ExtractedDocument(asset_id=asset.asset_id, parser_name=self.name)
        max_rows = (config or {}).get("max_rows")

        if asset.detected_format == AssetFormat.JSONL:
            records = []
            for idx, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines()):
                if not line.strip():
                    continue
                if max_rows is not None and len(records) >= int(max_rows):
                    break
                records.append(self._record(asset.asset_id, json.loads(line), f"$[{idx}]"))
            doc.record_groups.append(
                RecordGroup(
                    name=path.name,
                    records=records,
                    locator=SourceLocator(asset_id=asset.asset_id, json_path="$"),
                )
            )
            return doc

        data = json.loads(path.read_text(encoding="utf-8-sig"))
        self._walk(doc, asset.asset_id, data, "$", "root", max_rows)
        return doc

    def _record(self, asset_id: str, obj: Any, path: str) -> dict[str, ExtractedValue]:
        if isinstance(obj, dict):
            return {
                str(k): ExtractedValue(
                    raw_value=v,
                    locator=SourceLocator(asset_id=asset_id, json_path=f"{path}.{k}"),
                )
                for k, v in obj.items()
            }
        return {"value": ExtractedValue(raw_value=obj, locator=SourceLocator(asset_id=asset_id, json_path=path))}

    def _walk(self, doc, asset_id, value, path, name, max_rows):
        if isinstance(value, list):
            items = value[: int(max_rows)] if max_rows is not None else value
            doc.record_groups.append(
                RecordGroup(
                    name=name,
                    records=[self._record(asset_id, item, f"{path}[{i}]") for i, item in enumerate(items)],
                    locator=SourceLocator(asset_id=asset_id, json_path=path),
                )
            )
            return

        if isinstance(value, dict):
            scalars = {}
            for key, item in value.items():
                child = f"{path}.{key}"
                if isinstance(item, (dict, list)):
                    self._walk(doc, asset_id, item, child, str(key), max_rows)
                else:
                    scalars[str(key)] = ExtractedValue(
                        raw_value=item,
                        locator=SourceLocator(asset_id=asset_id, json_path=child),
                    )
            if scalars:
                doc.record_groups.append(
                    RecordGroup(
                        name=name,
                        records=[scalars],
                        locator=SourceLocator(asset_id=asset_id, json_path=path),
                    )
                )
            return

        doc.record_groups.append(
            RecordGroup(
                name=name,
                records=[{"value": ExtractedValue(raw_value=value, locator=SourceLocator(asset_id=asset_id, json_path=path))}],
                locator=SourceLocator(asset_id=asset_id, json_path=path),
            )
        )
