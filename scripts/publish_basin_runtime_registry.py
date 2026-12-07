"""Publish additive canonical/spatial files to the existing app volume, with readback."""
import json
import subprocess
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.ingest_china_hydropower import publish_registry
from scripts.ingest_basin_geoai_context import digest


def main():
    folder=ROOT/'output/basin-coverage/continuation-20261118/runtime-publication';folder.mkdir(exist_ok=True)
    container='ai-su-app-1';base='/var/lib/ai-su/parser'
    def run(*args):return subprocess.run(['docker',*args],check=True,capture_output=True,text=True).stdout.strip()
    def remote_sha(path):
        return run('exec',container,'python','-c',"import pathlib,hashlib,sys;p=pathlib.Path(sys.argv[1]);print(hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else 'MISSING')",path)
    remote=base+'/canonical/entities.jsonl';before=remote_sha(remote)
    backup=folder/('entities-before-'+before[:12]+'.jsonl')
    if before!='MISSING':
        run('cp',container+':'+remote,str(backup))
        if digest(backup)!=before:raise ValueError('Runtime registry changed while reading')
    else:
        # Existing volume has no canonical file publication. Seed the checked
        # project registry; DWH and GraphDB remain the authoritative entities.
        backup=ROOT/'AI-For-Energy-parser/storage/canonical/entities.jsonl'
    prepared=folder/'entities-prepared.jsonl';prepared.write_bytes(backup.read_bytes())
    records=json.loads((folder.parent/'china-hydropower/canonical-entities.json').read_text(encoding='utf8'))
    added=publish_registry(records,prepared)
    if remote_sha(remote)!=before:raise ValueError('Runtime registry changed concurrently')
    run('exec',container,'python','-c',"from pathlib import Path;import sys;[Path(p).mkdir(parents=True,exist_ok=True) for p in sys.argv[1:]]",base+'/canonical',base+'/bronze/spatial_representations')
    if added or before=='MISSING':run('cp',str(prepared),container+':'+remote)
    if remote_sha(remote)!=digest(prepared):raise ValueError('Runtime registry readback mismatch')
    spatial=json.loads((folder.parent/'china-hydropower/published-spatial-records.json').read_text(encoding='utf8'))
    export=json.loads((folder.parent/'canonical-hpp-verification.json').read_text(encoding='utf8'))
    spatial_by_id={row['spatial_id']:row for row in spatial}
    for proof in export['sources']:
        local=ROOT/proof['path']
        if digest(local)!=proof['sha256']:raise ValueError('HPP publication source changed')
        row=json.loads(local.read_text(encoding='utf8'));spatial_by_id[row['spatial_id']]=row
    proofs=[]
    for row in spatial_by_id.values():
        name=row['spatial_id']+'.json';local=ROOT/'AI-For-Energy-parser/storage/bronze/spatial_representations'/name
        target=base+'/bronze/spatial_representations/'+name;expected=digest(local);old=remote_sha(target)
        if old not in ('MISSING',expected):raise ValueError('Conflicting runtime spatial record')
        if old=='MISSING':run('cp',str(local),container+':'+target)
        if remote_sha(target)!=expected:raise ValueError('Runtime spatial readback mismatch')
        proofs.append({'path':local.relative_to(ROOT).as_posix(),'sha256':expected,'runtime_path':target})
    result={'status':'VERIFIED','registry_entities_added':added,'registry_before_sha256':before,
            'registry_after_sha256':digest(prepared),'backup':backup.relative_to(ROOT).as_posix(),'spatial_records':proofs}
    (folder/'receipt.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps({'status':'VERIFIED','registry_entities_added':added,'spatial_records_verified':len(proofs)}))


if __name__=='__main__':main()
