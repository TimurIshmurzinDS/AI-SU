"""Export only the mask-revision fix as hunks, tests and a read-only verifier."""
from pathlib import Path
import difflib
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'release/AI-SU_MASK_REVISION_2026_10_27.zip'


def preimage(name, replacements):
    after = (ROOT / name).read_text(encoding='utf-8')
    before = after
    for old, new in replacements:
        assert before.count(new) == 1, (name, new)
        before = before.replace(new, old, 1)
    return before, after


def main():
    snapshots = {}
    snapshots['backend/eo/archive_analysis.py'] = preimage('backend/eo/archive_analysis.py', [
        ('root: Path = DEFAULT_JOB_ROOT, palette: str = "cyan") -> bytes:',
         'root: Path = DEFAULT_JOB_ROOT, palette: str = "cyan",\n                           expected_sha256: str | None = None) -> bytes:'),
        ('or not TILE_ID.fullmatch(tile_id) or palette not in {"cyan", "orange"}):',
         'or not TILE_ID.fullmatch(tile_id) or palette not in {"cyan", "orange"}\n            or (expected_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", expected_sha256))):'),
        ('', '    if expected_sha256 is not None and expected_sha256 != entry.get("sha256"):\n        # A valid new publication can have the same plan/job ID but new pixels.\n        # Never substitute it for evidence referenced by an older saved report.\n        raise ValueError("FULL_EXTENT_MASK_REVISION_MISMATCH")\n'),
        ('    if target.parent != (job_path / "months" / month).resolve() or archive_jobs._sha(target) != entry.get("sha256"):\n',
         '    if target.parent != (job_path / "months" / month).resolve():\n        raise ValueError("FULL_EXTENT_MASK_CHECKSUM_MISMATCH")\n    # Verify and render one immutable byte snapshot. Hashing the path and later\n    # reopening it races the publisher\'s atomic replacement of that same path.\n    snapshot = target.read_bytes()\n    if hashlib.sha256(snapshot).hexdigest() != entry.get("sha256"):\n'),
        ('    import rasterio\n', '    from rasterio.io import MemoryFile\n'),
        ('    with rasterio.open(target) as raster:', '    with MemoryFile(snapshot) as memory, memory.open() as raster:'),
        ('f"{item[\'tile_id\']}.png"', 'f"{item[\'tile_id\']}.png?sha256={item[\'sha256\']}"'),
    ])
    snapshots['backend/eo/routes.py'] = preimage('backend/eo/routes.py', [
        ('Query, UploadFile', 'Query, Request, UploadFile'),
        ('tile_id: str,\n                            palette: str = Query("cyan", pattern="^(cyan|orange)$")):',
         'tile_id: str, request: Request,\n                            palette: str = Query("cyan", pattern="^(cyan|orange)$"),\n                            sha256: str | None = Query(None, pattern="^[0-9a-f]{64}$")):'),
        ('', '    if len(request.query_params.getlist("sha256")) > 1:\n        raise HTTPException(422, "FULL_EXTENT_MASK_REVISION_PIN_AMBIGUOUS",\n                            headers={"Cache-Control": "no-store"})\n'),
        ('palette=palette)\n    except (ValueError, FileNotFoundError, OSError):',
         'palette=palette, expected_sha256=sha256)\n    except ValueError as exc:\n        if str(exc) == "FULL_EXTENT_MASK_REVISION_MISMATCH":\n            raise HTTPException(409, "FULL_EXTENT_MASK_REVISION_MISMATCH",\n                                headers={"Cache-Control": "no-store"}) from None\n        raise HTTPException(404, "FULL_EXTENT_MASK_NOT_AVAILABLE") from None\n    except (FileNotFoundError, OSError):'),
        ('headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}',
         'headers={"Cache-Control": "private, max-age=3600" if sha256 else "no-store",\n                             "X-Content-Type-Options": "nosniff"}'),
    ])
    model_name = 'frontend/src/features/surfaceArea/model.ts'
    model = (ROOT / model_name).read_text(encoding='utf-8')
    first, end = model.index('export function areaMaskUrl('), model.index('export function areaMonthCounts(')
    snapshots[model_name] = (model[:first] + model[end:], model)
    component = 'frontend/src/features/surfaceArea/SurfaceAreaAttachment.tsx'
    snapshots[component] = preimage(component, [
        ('areaChartRows, areaMonthCounts', 'areaChartRows, areaMaskUrl, areaMonthCounts'),
        ('            const separator = tile.url.includes("?") ? "&" : "?";\n            const layer = L.imageOverlay(`${API}${tile.url}${separator}palette=${palette}`,',
         '            const url = areaMaskUrl(tile, palette);\n            if (!url) { setMaskError(true); continue; }\n            const layer = L.imageOverlay(`${API}${url}`,'),
    ])
    snapshots['backend/eo/test_archive_analysis.py'] = preimage('backend/eo/test_archive_analysis.py', [
        ('    assert series["observations"][0]["mask_tiles"][0]["url"].endswith(".png")\n',
         '    from urllib.parse import parse_qs, urlsplit\n    tile = series["observations"][0]["mask_tiles"][0]\n    assert urlsplit(tile["url"]).path.endswith(".png")\n    assert parse_qs(urlsplit(tile["url"]).query) == {"sha256": [tile["sha256"]]}\n'),
        ('    original_sha = jobs._sha\n', '    from pathlib import Path\n    original_read = Path.read_bytes\n'),
        ('    def tracked_sha(file):', '    def tracked_read(file):'),
        ('        return original_sha(file)', '        return original_read(file)'),
        ('    monkeypatch.setattr(jobs, "_sha", tracked_sha)', '    monkeypatch.setattr(Path, "read_bytes", tracked_read)'),
    ])
    payload = {'mask-revision.patch': ''.join(
        ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                    fromfile='a/' + name, tofile='b/' + name))
        for name, (before, after) in snapshots.items()).encode()}
    names = ['tests/test_open_water_mask_revision.py', 'frontend/src/features/surfaceArea/model.test.mjs',
             'frontend/src/features/surfaceArea/serverAcceptance.test.mjs', 'scripts/verify_open_water_ui.mjs',
             'scripts/open_water_ui_contract.mjs', 'docs/OPEN_WATER_UI_ACCEPTANCE_RU.md',
             'docs/OPEN_WATER_MASK_REVISION_RU.md']
    for name in names:
        payload[name] = (ROOT / name).read_bytes()
    manifest = {'kind': 'MASK_REVISION_PATCH_AND_READ_ONLY_UI_VERIFIER', 'version': '2026-10-27',
                'public_deployment': 'NOT_PERFORMED', 'scientific_validation': 'COMPUTED_UNVALIDATED',
                'archive_reinstall_required': False,
                'patch_sources': [{'path': name, 'preimage_sha256': hashlib.sha256(before.encode()).hexdigest(),
                                   'postimage_sha256': hashlib.sha256(after.encode()).hexdigest()}
                                  for name, (before, after) in snapshots.items()],
                'files': [{'path': name, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
                          for name, data in payload.items()]}
    payload['manifest.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode()
    payload['READ_ME_FIRST_RU.txt'] = ('Точечная правка привязки масок к сохранённым отчётам.\n'
        'Распаковать отдельно, не поверх production.\n'
        'Интеграция: docs/OPEN_WATER_MASK_REVISION_RU.md.\n'
        'Архив данных/модель/БД переустанавливать не требуется.\n'
        'Backend и frontend обновляются вместе. Старые исходники сервера не перезаписывать целиком.\n'
        'Это не подтверждение публикации на домене или научной точности.\n').encode()
    with zipfile.ZipFile(TARGET, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in payload.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(TARGET) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(payload)
        assert all(archive.read(name) == data for name, data in payload.items())
    digest = hashlib.sha256(TARGET.read_bytes()).hexdigest()
    with TARGET.with_suffix('.zip.sha256').open('x', encoding='ascii') as stream:
        stream.write(f'{digest}  {TARGET.name}\n')
    print(json.dumps({'path': str(TARGET), 'bytes': TARGET.stat().st_size, 'members': len(payload), 'sha256': digest}))


if __name__ == '__main__':
    main()
