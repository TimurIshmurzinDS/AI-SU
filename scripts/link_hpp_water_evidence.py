"""Validate exact documented HPP/water links; additive immutable import, dry-run default."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from sqlalchemy import inspect,text

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
RELATIONS={'LOCATED_ON_RIVER','USES_WATER_FROM','DOCUMENTED_DOWNSTREAM_CONNECTION','WITHIN_RIVER_PROTECTION_ZONE'}
DDL='''CREATE TABLE IF NOT EXISTS reviewed_hpp_water_link (
 link_id TEXT PRIMARY KEY,hpp_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),
 water_entity_id TEXT NOT NULL REFERENCES dim_entity(entity_id),relation_type TEXT NOT NULL,
 source_id TEXT NOT NULL,source_url TEXT NOT NULL,source_sha256 TEXT NOT NULL,
 source_locator TEXT NOT NULL,metadata_json TEXT NOT NULL)'''


def link_id(row,source):
    identity=[row['hpp_entity_id'],row['water_entity_id'],row['relation_type'],source['source_id'],source['sha256'],row['source_locator']]
    return 'hppwater_'+hashlib.sha256(json.dumps(identity,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()[:32]


def apply_links(payload,db,*,root=ROOT,apply=False):
    if payload.get('schema_version')!='reviewed-hpp-water-links/v1':raise ValueError('Invalid link manifest schema')
    root=Path(root).resolve();sources={};texts={};rows=[];seen=set()
    for source in payload['sources']:
        sid=source['source_id']
        if sid in sources:raise ValueError('Duplicate source identity')
        path=(root/source['local_path']).resolve()
        if Path(source['local_path']).is_absolute() or not path.is_relative_to(root) or not path.is_file():raise ValueError('Unsafe or missing source path')
        if hashlib.sha256(path.read_bytes()).hexdigest()!=source['sha256']:raise ValueError('Source hash mismatch')
        if urlparse(source['url']).scheme not in {'http','https'} or not urlparse(source['url']).netloc:raise ValueError('Invalid public source URL')
        if path.suffix.lower()=='.pdf':
            import pymupdf
            with pymupdf.open(path) as doc:original=' '.join(page.get_text() for page in doc)
        else:original=BeautifulSoup(path.read_bytes(),'html.parser').get_text(' ',strip=True)
        sources[sid]=source;texts[sid]=' '.join(original.split())
    for item in payload['links']:
        source=sources.get(item['source_id'])
        if not source or item['relation_type'] not in RELATIONS or item['link_id']!=link_id(item,source) or item['link_id'] in seen:
            raise ValueError('Invalid link identity')
        seen.add(item['link_id'])
        for proof in [item,*item.get('evidence_chain',[])]:
            if not proof.get('source_locator') or not proof.get('quote') or ' '.join(proof['quote'].split()) not in texts.get(proof['source_id'],''):
                raise ValueError('Documented quote/chain missing from archived source')
        if not item.get('identity_basis') or item['water_entity_type'] not in {'river','lake','reservoir'}:
            raise ValueError('Reviewed endpoint identity proof required')
        metadata={k:item[k] for k in ['quote','identity_basis','hpp_canonical_name','water_canonical_name','water_entity_type']}
        metadata['evidence_chain']=[{**proof,'source_url':sources[proof['source_id']]['url'],'source_sha256':sources[proof['source_id']]['sha256']} for proof in item.get('evidence_chain',[])]
        metadata.update(evidence_basis='EXPLICIT_ARCHIVED_DOCUMENT',causal_inference_allowed=False,
                        quantitative_flow_inference_allowed=False,limitations=item.get('limitations',[]))
        rows.append({k:item[k] for k in ['link_id','hpp_entity_id','water_entity_id','relation_type','source_id','source_locator']}|
                    {'source_url':source['url'],'source_sha256':source['sha256'],'metadata_json':json.dumps(metadata,ensure_ascii=False,sort_keys=True,allow_nan=False)})
    if not rows:raise ValueError('No reviewed links')
    with db.begin() as c:
        for item in payload['links']:
            for endpoint,expected_type,expected_name in [(item['hpp_entity_id'],'hydropower_plant',item['hpp_canonical_name']),
                    (item['water_entity_id'],item['water_entity_type'],item['water_canonical_name'])]:
                actual=c.execute(text('SELECT entity_type,canonical_name FROM dim_entity WHERE entity_id=:id'),{'id':endpoint}).first()
                if not actual or tuple(actual)!=(expected_type,expected_name):raise ValueError('Exact canonical endpoint identity mismatch')
        if inspect(c).has_table('reviewed_hpp_water_link'):
            for row in rows:
                previous=c.execute(text('SELECT * FROM reviewed_hpp_water_link WHERE link_id=:link_id'),row).mappings().first()
                if previous and any(previous[k]!=v for k,v in row.items()):raise ValueError('Existing link evidence is immutable')
        if apply:
            c.execute(text(DDL))
            for row in rows:
                c.execute(text(f'INSERT INTO reviewed_hpp_water_link ({",".join(row)}) VALUES ({",".join(":"+k for k in row)}) ON CONFLICT(link_id) DO NOTHING'),row)
    return {'applied':apply,'links':len(rows),'hpp_entities':len({row['hpp_entity_id'] for row in rows}),
            'water_entities':len({row['water_entity_id'] for row in rows}),'existing_tables_modified':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    from backend.analytics.service import engine
    db=engine()
    try:print(json.dumps(apply_links(json.loads(args.source.read_text(encoding='utf-8')),db,apply=args.apply)))
    finally:db.dispose()


if __name__=='__main__':main()
