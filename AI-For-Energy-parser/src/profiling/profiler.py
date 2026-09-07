import json
from pathlib import Path
from src.core.config import settings
from src.extraction.models import ExtractedDocument
from src.profiling.fingerprint import build_schema_fingerprint
from src.profiling.models import ColumnProfile, StructuralProfile, TableProfile
from src.profiling.type_inference import infer_column_type


class StructuralProfiler:
    def profile(self, document: ExtractedDocument) -> StructuralProfile:
        profile = StructuralProfile(
            asset_id=document.asset_id,
            parser_name=document.parser_name,
            text_block_count=len(document.text_blocks),
            record_group_count=len(document.record_groups),
            spatial_feature_count=len(document.spatial_features),
            image_count=len(document.images),
            linked_asset_count=len(document.linked_assets),
        )

        for table in document.tables:
            columns = []
            for index, name in enumerate(table.columns):
                values = [row[index].raw_value if index < len(row) else None for row in table.rows]
                non_null = [v for v in values if v not in (None, "")]
                unique_map = {}
                for value in non_null:
                    unique_map.setdefault(repr(value), value)
                unique = list(unique_map.values())
                kind, confidence = infer_column_type(values)
                numeric = [v for v in non_null if isinstance(v, (int, float)) and not isinstance(v, bool)]

                columns.append(
                    ColumnProfile(
                        name=name,
                        row_count=len(values),
                        null_count=len(values) - len(non_null),
                        null_ratio=(len(values) - len(non_null)) / len(values) if values else 0.0,
                        unique_count=len(unique),
                        unique_ratio=len(unique) / len(non_null) if non_null else 0.0,
                        inferred_type=kind,
                        type_confidence=confidence,
                        samples=unique[:10],
                        min_value=min(numeric) if numeric else None,
                        max_value=max(numeric) if numeric else None,
                    )
                )

            profile.table_profiles.append(
                TableProfile(
                    table_id=table.table_id,
                    name=table.name,
                    row_count=len(table.rows),
                    column_count=len(table.columns),
                    columns=columns,
                )
            )

        profile.schema_fingerprint = build_schema_fingerprint(profile)
        return profile

    def save(self, profile: StructuralProfile) -> Path:
        settings.profiles_dir.mkdir(parents=True, exist_ok=True)
        path = settings.profiles_dir / f"{profile.asset_id}.json"
        path.write_text(
            json.dumps(profile.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path
