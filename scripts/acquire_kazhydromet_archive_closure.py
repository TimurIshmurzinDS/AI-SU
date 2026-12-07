"""Acquire the enumerated basin annual PDFs through the existing parser stores.

No numeric DWH inference: annual table interpretation is a separate reviewed step.
"""
from pathlib import Path
import argparse,hashlib,json,os,sys
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[1]
PARSER=ROOT/'AI-For-Energy-parser'
OUT=ROOT/'output/ecodata-kazhydromet-closure-20261118/kazhydromet'

def checked_pdf(path,expected=None):
    raw=Path(path).read_bytes()
    if not raw.startswith(b'%PDF-'):raise ValueError('Source is not a PDF')
    sha=hashlib.sha256(raw).hexdigest()
    if expected and sha!=expected:raise ValueError('Source SHA mismatch')
    return sha

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--acquire',action='store_true');ap.add_argument('--parse',action='store_true');args=ap.parse_args()
    os.chdir(PARSER);sys.path.insert(0,str(PARSER))
    from src.storage.catalog import AssetCatalog
    from src.ingestion.service import IngestionService
    from src.sources.automatic.downloader import HTTPDownloader
    from src.core.enums import SourceOrigin
    import fitz
    inventory=json.loads((OUT/'live-inventory.json').read_text(encoding='utf-8'))
    assets=list(AssetCatalog().iter_assets());service=IngestionService();downloader=HTTPDownloader(timeout=120)
    receipt_path=OUT/'annual-parser-receipt.json'
    previous=json.loads(receipt_path.read_text(encoding='utf-8')) if receipt_path.exists() else {'records':[]}
    byyear={r['year']:r for r in previous['records']};records=[]
    for item in inventory['annual_links']:
        row={'year':item['year'],'url':item['url'],'observation_period_basis':'archive label; individual table periods require interpretation'}
        try:
            asset=next((a for a in assets if a.source_url==item['url']),None)
            if asset is None:
                if not args.acquire:row['status']='DOWNLOAD_REQUIRED';records.append(row);continue
                if item['year']==2023:
                    local=PARSER/'storage/evidence/basin-water-resources-20261104/kazhydromet-water-resources-2023.pdf'
                    checked_pdf(local,'0a292b70fd8503ce79fdafa5dab8cb4b48f9e066b9e66467bb21510c30e8867a');origin=SourceOrigin.MANUAL
                else:
                    download=downloader.download(item['url']);local=download.local_path;checked_pdf(local);origin=SourceOrigin.AUTO_DOWNLOAD
                asset=service.ingest_local_file(local,source_origin=origin,source_name='kazhydromet',source_url=item['url'],region_hint='Balkhash-Alakol, Kazakhstan',extra_metadata={'kazhydromet_product':'eds_annual_ibb','source_page_url':inventory['pages']['annual_archive']['url'],'observation_year_candidate':item['year'],'scope_id':'balkhash-alakol-kz-v1','aggregate_not_daily':True})
                assets.append(asset)
            path=Path(asset.stored_path);sha=checked_pdf(path,asset.sha256)
            row.update(asset_id=asset.asset_id,raw_path=path.resolve().relative_to(ROOT).as_posix(),sha256=sha,bytes=path.stat().st_size,status='RAW_VERIFIED')
            text_path=OUT/'annual-text'/f'{item["year"]}-{sha[:12]}.json'
            text_path.parent.mkdir(parents=True,exist_ok=True)
            if not text_path.exists():
                with fitz.open(path) as pdf:
                    pages=[{'page':i+1,'text':page.get_text()}for i,page in enumerate(pdf)]
                text_path.write_text(json.dumps({'source_sha256':sha,'pages':pages},ensure_ascii=False),encoding='utf-8')
            row['text_path']=text_path.relative_to(ROOT).as_posix();row['text_sha256']=hashlib.sha256(text_path.read_bytes()).hexdigest()
            document=PARSER/'storage/extracted'/asset.asset_id/'document.json'
            if args.parse and not document.exists():
                service.parse_asset(asset)
            if document.exists():
                content=json.loads(document.read_text(encoding='utf-8'))
                row.update(status='PARSED',document_path=document.relative_to(ROOT).as_posix(),document_sha256=hashlib.sha256(document.read_bytes()).hexdigest(),table_count=len(content.get('tables',[])),block_count=len(content.get('text_blocks',[])))
        except Exception as exc:row.update(status='FAILED',error=f'{type(exc).__name__}: {exc}')
        records.append(row)
        receipt_path.write_text(json.dumps({'retrieved_at':datetime.now(timezone.utc).isoformat(),'scope_id':'balkhash-alakol-kz-v1','records':records,'pending_years':[r['year']for r in inventory['annual_links'] if r['year']not in {x['year']for x in records}]},ensure_ascii=False,indent=2),encoding='utf-8')
        print(item['year'],row['status'],flush=True)
    return 0 if all(r['status']!='FAILED'for r in records)else 1

if __name__=='__main__':raise SystemExit(main())
