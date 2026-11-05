"""Stage and publish a private, additive Ili-Balkhash evidence package.

Default inventories/stages only. --publish checks existing repository privacy
before any upload. Remote files outside the version prefix are never deleted.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def sha256(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''): digest.update(chunk)
    return digest.hexdigest()

REPO='TimurIshmurzinDS/AI-Su-dataset'
PREFIX='ili-balkhash/2026-11-04'
STAGE=ROOT/'release/staging/ili-balkhash-2026-11-04'
RESOURCE_DATA=(
    'backend/resources/kazakhstan-national-hydroposts.geojson',
    'backend/resources/kazakhstan-osm-hydrorivers-name-links.json',
    'backend/resources/open-water-aois/aoi-registry-v1.geojson',
    'backend/resources/open-water-aois/aoi-registry-v1.json',
)


def safe_file(root,relative):
    root=Path(root).resolve()
    p=(root/relative).resolve()
    if Path(relative).is_absolute() or '..' in Path(relative).parts or not p.is_relative_to(root):
        raise ValueError('Unsafe package path')
    return p


def inventory(root=ROOT):
    root=Path(root).resolve(); selected=set(); missing=[]
    for name in RESOURCE_DATA:
        path=safe_file(root,name)
        if path.is_file(): selected.add(path)
        else: missing.append(name)
    for directory in ['data/assessment_context','output/basin-coverage','output/assessment-evidence']:
        selected.update(p for p in (root/directory).rglob('*') if p.is_file() and p.suffix not in {'.lock','.pyc'})
    for pattern in ['2026-11-04*.md','2026-11-04*.json','2026-11-05*.md','2026-11-05*.json','ili-balkhash*.md']:
        selected.update((root/'docs/reports').glob(pattern))
    def refs(value):
        if isinstance(value,dict):
            for k,v in value.items():
                if k in {'local_path','text_path','path'} and isinstance(v,str) and v.startswith(('AI-For-Energy-parser/storage/evidence/','output/basin-coverage/')):
                    p=safe_file(root,v)
                    if p.is_file(): selected.add(p)
                    else: missing.append(v)
                else: refs(v)
        elif isinstance(value,list):
            for v in value: refs(v)
    for p in list(selected):
        if p.suffix=='.json':
            # json.loads(bytes) detects UTF-8/16/32 BOMs without changing source bytes.
            refs(json.loads(p.read_bytes()))
    # Only current publication jobs, not the entire satellite archive.
    old_manifest=root/'data/assessment_context/ili_balkhash_satellite_manifest.json'
    new_manifest=root/'data/assessment_context/ili_balkhash_basin_satellite_manifest.json'
    satellite_jobs=json.loads(old_manifest.read_text(encoding='utf-8'))['jobs']
    if new_manifest.is_file():satellite_jobs+=json.loads(new_manifest.read_text(encoding='utf-8'))['jobs']
    for job in satellite_jobs:
        job_id=job['job_id']
        if not job_id.startswith('open-s2-') or '/' in job_id or '\\' in job_id: raise ValueError('Invalid satellite job ID')
        d=safe_file(root,'AI-For-Energy-parser/storage/eo/full_extent/'+job_id)
        selected.update(p for p in d.rglob('*') if p.is_file() and p.suffix in {'.json','.tif'})
    # Bounded current CHIRPS archives, including available full COG downloads.
    chirps=root/'AI-For-Energy-parser/storage/evidence/chirps_v3'
    selected.update(p for p in chirps.rglob('*') if p.is_file() and p.suffix in {'.json','.tif','.cog'})
    source_cache=root/'AI-For-Energy-parser/storage/evidence/s2_cog_sources'
    selected.update(p for p in source_cache.rglob('*') if p.is_file() and p.suffix in {'.json','.tif'})
    for directory in ('jrc_v15','worldpop'):
        archive=root/'AI-For-Energy-parser/storage/evidence'/directory
        selected.update(p for p in archive.rglob('*') if p.is_file() and p.suffix in {'.json','.tif','.pdf'})
    rows=[]
    for p in sorted(selected):
        relative=p.relative_to(root).as_posix()
        if p.resolve()!=safe_file(root,relative) or p.is_symlink(): raise ValueError('Linked source is not allowed')
        rows.append({'path':relative,'bytes':p.stat().st_size,'sha256':sha256(p)})
    return rows,sorted(set(missing))


def stage(root=ROOT, destination=STAGE):
    rows,missing=inventory(root)
    if missing: raise ValueError(f'Referenced evidence files missing: {missing}')
    destination=Path(destination).resolve()
    if not destination.is_relative_to(Path(root).resolve()/'release/staging'): raise ValueError('Stage must remain inside release/staging')
    destination.mkdir(parents=True,exist_ok=True)
    for row in rows:
        src=safe_file(root,row['path']);target=safe_file(destination,row['path'])
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(src,target)
        if sha256(target)!=row['sha256']: raise ValueError('Source changed during staging')
    manifest={'schema':'ili-balkhash-private-package/v1','visibility':'private','repository':REPO,'prefix':PREFIX,
        'created_at':datetime.now(timezone.utc).isoformat(),'files':rows,'total_bytes':sum(r['bytes'] for r in rows),
        'limitations':['Incremental evidence package, not a full database or model snapshot.',
            'Contains current publication satellite job artifacts; upstream satellite COG URLs remain remote references.',
            'Includes regional CHIRPS windows for all months and only full COG files actually downloaded.',
            'HydroSHEDS selected basin geometries are included; large global upstream ZIPs remain source URL/hash references.',
            'Scientific limitations and unvalidated satellite classifications remain as declared in source manifests.'],
        'safety':{'credentials_included':False,'environment_files_included':False,'remote_deletions':False}}
    (destination/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    # Fail closed if a previous staging run left files not in this manifest.
    expected={r['path'] for r in rows}|{'manifest.json'}
    actual={p.relative_to(destination).as_posix() for p in destination.rglob('*') if p.is_file()}
    if actual!=expected: raise ValueError('Unexpected stale staging files; inspect stage before publishing')
    return manifest


def verify_remote_entry(local,entry):
    if entry.size!=local.stat().st_size: raise ValueError('Remote size mismatch')
    lfs=entry.lfs
    if lfs:
        expected=lfs.get('sha256') if isinstance(lfs,dict) else lfs.sha256
        if sha256(local)!=expected: raise ValueError('Remote LFS checksum mismatch')
        return 'LFS_SHA256'
    data=local.read_bytes()
    blob=hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
    if blob!=entry.blob_id: raise ValueError('Remote Git blob checksum mismatch')
    return 'GIT_BLOB_SHA1'


def publish(destination=STAGE,*,verify_only=False):
    from huggingface_hub import HfApi,get_token,hf_hub_download
    from scripts.publish_hf_dataset import read_local_env
    destination=Path(destination)
    manifest=json.loads((destination/'manifest.json').read_text(encoding='utf-8'))
    if manifest['visibility']!='private' or manifest['repository']!=REPO or manifest['prefix']!=PREFIX: raise ValueError('Unexpected publication target')
    for row in manifest['files']:
        if sha256(safe_file(destination,row['path']))!=row['sha256']: raise ValueError('Staged checksum mismatch')
    env=read_local_env(ROOT/'.env')
    token=os.getenv('HF_TOKEN') or env.get('HF_TOKEN') or env.get('Hugging_face_token') or get_token()
    if not token: raise RuntimeError('Hugging Face token is not configured')
    secret=token.encode()
    for row in manifest['files']:
        with safe_file(destination,row['path']).open('rb') as stream:
            tail=b''
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                combined=tail+chunk
                if secret in combined: raise ValueError('Credential detected in staged artifact; upload refused')
                tail=combined[-len(secret):]
    api=HfApi(token=token)
    before=api.repo_info(REPO,repo_type='dataset')
    if before.private is not True: raise RuntimeError('Refusing upload: existing repository must be private')
    print('Existing Hugging Face dataset verified PRIVATE; configured token absent from staged payload.',flush=True)
    expected=[r['path'] for r in manifest['files']]+['manifest.json']
    commit=None
    if not verify_only:
        commit=api.upload_folder(repo_id=REPO,repo_type='dataset',folder_path=str(destination),path_in_repo=PREFIX,
            allow_patterns=expected,commit_message='Add Ili-Balkhash basin evidence 2026-11-04',parent_commit=before.sha)
    revision=commit.oid if commit else before.sha
    after=api.repo_info(REPO,repo_type='dataset',revision=revision,files_metadata=True)
    if after.private is not True: raise RuntimeError('Repository privacy changed')
    entries={s.rfilename:s for s in after.siblings}
    previous={s.rfilename for s in before.siblings}
    if not previous.issubset(entries): raise RuntimeError('Unexpected removal of existing remote files')
    methods={}
    for rel in expected:
        name=PREFIX+'/'+rel
        if name not in entries: raise ValueError('Remote file missing: '+rel)
        local=safe_file(destination,rel)
        method=verify_remote_entry(local,entries[name]);methods[method]=methods.get(method,0)+1
    # Independently download the small manifest at the pinned commit.
    downloaded=Path(hf_hub_download(REPO,PREFIX+'/manifest.json',repo_type='dataset',revision=revision,token=token))
    if sha256(downloaded)!=sha256(destination/'manifest.json'): raise ValueError('Downloaded manifest mismatch')
    report={'status':'VERIFIED','private':True,'repository':REPO,'prefix':PREFIX,'commit_sha':revision,
        'commit_url':f'https://huggingface.co/datasets/{REPO}/commit/{revision}',
        'files_verified':len(expected),'payload_bytes':manifest['total_bytes'],'verification_methods':methods,
        'manifest_download_sha256':sha256(downloaded),'existing_remote_paths_preserved':True}
    (ROOT/'release/basin_hf_publication.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


def restore(revision,manifest_sha256):
    """Restore pinned private data; differing local files are never overwritten."""
    import re
    from huggingface_hub import HfApi,get_token,hf_hub_download
    from scripts.publish_hf_dataset import read_local_env
    if not re.fullmatch(r'[a-f0-9]{40}',revision or '') or not re.fullmatch(r'[a-f0-9]{64}',manifest_sha256 or ''):
        raise ValueError('Restore requires exact --revision commit and --manifest-sha256')
    env=read_local_env(ROOT/'.env')
    token=os.getenv('HF_TOKEN') or env.get('HF_TOKEN') or env.get('Hugging_face_token') or get_token()
    api=HfApi(token=token)
    if api.repo_info(REPO,repo_type='dataset',revision=revision).private is not True: raise ValueError('Expected private repository')
    manifest_path=Path(hf_hub_download(REPO,PREFIX+'/manifest.json',repo_type='dataset',revision=revision,token=token))
    if sha256(manifest_path)!=manifest_sha256: raise ValueError('Pinned manifest checksum mismatch')
    manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('repository')!=REPO or manifest.get('prefix')!=PREFIX: raise ValueError('Unexpected restore target')
    allowed=('data/assessment_context/','output/basin-coverage/','output/assessment-evidence/',
             'docs/reports/','AI-For-Energy-parser/storage/evidence/','AI-For-Energy-parser/storage/eo/full_extent/')
    pending=[]
    for row in manifest['files']:
        name=row['path'];local=safe_file(ROOT,name)
        if (not name.startswith(allowed) and name not in RESOURCE_DATA) or Path(name).name.startswith('.') or Path(name).suffix in {'.env','.key','.pem','.lock'}:
            raise ValueError('Forbidden restore destination')
        if local.exists():
            if not local.is_file() or sha256(local)!=row['sha256']: raise ValueError('Refusing differing existing file: '+name)
        else: pending.append((row,local))
    restored=0
    for row,local in pending:
        fetched=Path(hf_hub_download(REPO,PREFIX+'/'+row['path'],repo_type='dataset',revision=revision,token=token))
        if fetched.stat().st_size!=row['bytes'] or sha256(fetched)!=row['sha256']: raise ValueError('Downloaded evidence checksum mismatch')
        local.parent.mkdir(parents=True,exist_ok=True)
        # Exclusive creation preserves files another process may have created.
        with local.open('xb') as target,fetched.open('rb') as source: shutil.copyfileobj(source,target)
        restored+=1
    return {'status':'RESTORED','revision':revision,'restored_files':restored,'already_verified':len(manifest['files'])-restored}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--publish',action='store_true');p.add_argument('--verify-only',action='store_true')
    p.add_argument('--restore',action='store_true');p.add_argument('--revision');p.add_argument('--manifest-sha256')
    args=p.parse_args()
    if args.restore: result=restore(args.revision,args.manifest_sha256)
    elif args.verify_only: result=publish(verify_only=True)
    else:
        manifest=stage()
        print(json.dumps({'staged_files':len(manifest['files']),'staged_bytes':manifest['total_bytes']}),flush=True)
        result=publish() if args.publish else {'status':'STAGED','stage':str(STAGE)}
    print(json.dumps(result,indent=2))
