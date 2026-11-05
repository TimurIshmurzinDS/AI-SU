"""Bounded, checksummed full-COG fallback when remote window reads are slow."""
import copy
import hashlib
import json
from pathlib import Path
import re
import threading
import requests
from backend.eo.full_extent import read_scene_on_grid
from backend.eo.open_archive import safe_open_asset

LOCK=threading.Lock()


def cached_band(href,scene_id,band,root,max_bytes=300_000_000):
    if (not safe_open_asset(href) or not re.fullmatch(r'[A-Za-z0-9_-]{1,180}',scene_id)
            or band not in {'green','nir','scl'}):raise ValueError('Untrusted source or cache identity')
    folder=Path(root)/scene_id;folder.mkdir(parents=True,exist_ok=True)
    path=folder/(band+'.tif');sidecar=path.with_suffix('.json')
    if not path.resolve().is_relative_to(Path(root).resolve()):raise ValueError('Cache path escapes root')
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    with LOCK:
        if path.exists() and sidecar.exists():
            meta=json.loads(sidecar.read_bytes())
            if meta['url']!=href or meta['sha256']!=digest(path) or meta['bytes']!=path.stat().st_size:
                raise ValueError('Cached source identity/checksum changed')
            return path
        if sum(p.stat().st_size for p in Path(root).rglob('*.tif'))>2_000_000_000-max_bytes:
            raise ValueError('Source cache budget exhausted')
        temporary=path.with_suffix('.partial')
        try:
            with requests.get(href,stream=True,timeout=(10,90),allow_redirects=False) as response:
                response.raise_for_status()
                if response.status_code!=200:raise ValueError('Expected complete source response')
                size=0;checksum=hashlib.sha256()
                with temporary.open('wb') as stream:
                    for chunk in response.iter_content(1_048_576):
                        size+=len(chunk)
                        if size>max_bytes:raise ValueError('Source COG exceeds bounded size')
                        stream.write(chunk);checksum.update(chunk)
                declared=response.headers.get('Content-Length')
                if declared is not None and int(declared)!=size:raise ValueError('Incomplete COG download')
                meta={'url':href,'bytes':size,'sha256':checksum.hexdigest(),
                    'etag':response.headers.get('ETag'),'hash_scope':'COMPLETE_DOWNLOADED_SOURCE_COG'}
            temporary.replace(path)
            sidecar.write_text(json.dumps(meta,indent=2),encoding='utf-8')
            print(json.dumps({'cached_scene':scene_id,'band':band,'bytes':size}),flush=True)
            return path
        finally:temporary.unlink(missing_ok=True)


def reader_with_cache(root):
    def read(scene,tile):
        local=copy.deepcopy(scene)
        for key in ('green','nir','scl'):
            local['bands'][key]['href']=str(cached_band(scene['bands'][key]['href'],scene['scene_id'],key,root))
        # Only read paths produced by the checksummed trusted-URL cache above.
        return read_scene_on_grid(local,tile,allow_local=True)
    return read
