import hashlib
import json
from src.profiling.models import StructuralProfile


def build_schema_fingerprint(profile: StructuralProfile) -> str:
    payload = [
        {
            "name": table.name,
            "columns": [
                {"name": c.name.strip().lower(), "type": c.inferred_type}
                for c in table.columns
            ],
        }
        for table in profile.table_profiles
    ]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
