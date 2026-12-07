"""Explicit, versioned analytical scopes; historical publications are never relabelled."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
LEGACY_SCOPE='ili-balkhash-connected-v1'
KAZAKHSTAN_SCOPE='balkhash-alakol-kz-v1'
DEFAULT_SCOPE=KAZAKHSTAN_SCOPE

@dataclass(frozen=True)
class BasinScope:
    scope_id: str
    manifest_name: str
    basin_zone_id: str
    reference_name: str | None = None

SCOPES={
    LEGACY_SCOPE:BasinScope(LEGACY_SCOPE,'ili-balkhash-full-scope.json','ili-balkhash-full-basin','ili-balkhash-full-reference.json'),
    KAZAKHSTAN_SCOPE:BasinScope(KAZAKHSTAN_SCOPE,'balkhash-alakol-kz-scope.json','balkhash-alakol-kz-v1-basin'),
}

def config(scope_id=None):
    try:return SCOPES[scope_id or DEFAULT_SCOPE]
    except (KeyError,TypeError):raise ValueError('Unsupported analytical basin scope') from None

def checked_artifact(proof,*,root=None):
    root=Path(root or ROOT).resolve()
    path=(root/proof['path']).resolve()
    if not path.is_relative_to(root):raise RuntimeError('Basin artifact escapes project root')
    try:raw=path.read_bytes()
    except OSError as exc:raise RuntimeError('Reviewed basin artifact unavailable') from exc
    if hashlib.sha256(raw).hexdigest()!=proof.get('sha256'):
        raise RuntimeError('Reviewed basin artifact checksum mismatch')
    return json.loads(raw)

def load_scope(scope_id=None,*,root=None):
    selected=config(scope_id);root=Path(root or ROOT)
    try:manifest=json.loads((root/'data/assessment_context'/selected.manifest_name).read_text(encoding='utf-8'))
    except (OSError,ValueError) as exc:raise RuntimeError('Reviewed basin scope unavailable') from exc
    if selected.scope_id!=LEGACY_SCOPE:
        if manifest.get('scope_id')!=selected.scope_id:raise RuntimeError('Basin scope identity mismatch')
        checked_artifact(manifest['boundary'],root=root)
        zones=checked_artifact(manifest['zones'],root=root)
        if len(zones['features'])!=manifest['zones']['count']:raise RuntimeError('Basin zone count mismatch')
    return manifest
