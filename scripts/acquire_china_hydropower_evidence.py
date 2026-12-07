"""Archive bounded primary hydropower evidence; no entity or database writes."""
import json,sys
from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import requests
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.stage_china_hydropower import OUT,digest,save
SOURCES={
 'nilka-dam-register-2026':'https://www.xjnlk.gov.cn/xjnlk/c112936/202603/7be4cdeb7b8b43e08877b17b5a43c1a1.shtml',
 'halajun-acceptance-2016':'https://sthjt.xinjiang.gov.cn/xjepd/gwwjhh/201612/3dc82a3426a24dc987f5df69694f73d8.shtml',
 'ili-reservoir-register-2021':'https://www.xjyl.gov.cn/xjylz/c112428/202103/1e948e84c3464d20b808dbe80f18e620.shtml',
 'kushitayi-transmission-acceptance-2015':'https://sthjt.xinjiang.gov.cn/xjepd/gwwjhh/201512/d564b9e88c0346cc8c55361d223087af.shtml',
 'xinjiang-hydro-register-2021':'https://xjb.nea.gov.cn/UploadFiles/210330125514742.pdf',
 'gongliu-energy-plan-2025':'https://www.xjgl.gov.cn/xjgl/c114308/202511/c4d6ccb6026a4e0f92078d6ba858ba3d/files/巩留工业园区国土空间专项规划（2025-2035）环境影响报告书征求意见稿(1).pdf',
}
def acquire(item):
    key,url=item;folder=OUT/'primary-sources'/key;proof=folder/'source.json'
    if proof.exists():
        p=json.loads(proof.read_text(encoding='utf8'))
        if p.get('status')=='ACQUIRED' and digest(ROOT/p['path'])==p['sha256']:return p
    try:
        r=requests.get(url,timeout=(15,50));r.raise_for_status()
        if len(r.content)>30_000_000:raise ValueError('Unexpected source size')
        is_pdf=url.endswith('.pdf')
        if is_pdf and not r.content.startswith(b'%PDF'):raise ValueError('Not PDF')
        folder.mkdir(parents=True,exist_ok=True);raw=folder/('original.pdf' if is_pdf else 'original.html');raw.write_bytes(r.content)
        if not is_pdf:
            r.encoding='utf-8';text=' '.join(BeautifulSoup(r.text,'html.parser').get_text(' ',strip=True).split())
            (folder/'extracted.txt').write_text(text,encoding='utf8')
        p={'source_id':key,'source_url':url,'status':'ACQUIRED','http_status':r.status_code,'sha256':digest(raw),'path':raw.relative_to(ROOT).as_posix(),'bytes':len(r.content),'retrieved_at':datetime.now(timezone.utc).isoformat(),'purpose':'Facility identity/location descriptions only; public personnel/contact fields are not normalized or integrated.'}
    except Exception as e:p={'source_id':key,'source_url':url,'status':'UNAVAILABLE','error_type':type(e).__name__}
    save(proof,p);return p
if __name__=='__main__':
    with ThreadPoolExecutor(3) as pool:results=list(pool.map(acquire,SOURCES.items()))
    save(OUT/'primary-source-manifest.json',{'sources':results})
    print(json.dumps([{'source_id':r['source_id'],'status':r['status'],'bytes':r.get('bytes')} for r in results]))
