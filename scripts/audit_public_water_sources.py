from pathlib import Path
import requests,json,hashlib,concurrent.futures
from datetime import datetime,timezone
B=Path('output/basin-coverage/continuation-20261118/water-sources');B.mkdir(parents=True,exist_ok=True)
urls={
'dahiti-balkhash':'https://dahiti.dgfi.tum.de/en/91/water-level-altimetry/',
'grealm':'https://ipad.fas.usda.gov/cropexplorer/global_reservoir/',
'gfm-access':'https://extwiki.eodc.eu/en/GFM/DataAccess/REST-APIs',
'gfm-stac-doc':'https://www.docs.eodc.eu/notebooks/gfm-download.html',
'gdo-wcs-doc':'https://drought.emergency.copernicus.eu/data/wcs-service',
'gdo-spi-description':'https://drought.emergency.copernicus.eu/api/wcs?map=do_wcs&SERVICE=WCS&VERSION=2.0.0&REQUEST=DescribeCoverage&coverageID=spaST&SELECTED_TIMESCALE=01',
'gdo-wcs-capabilities':'https://drought.emergency.copernicus.eu/api/wcs?SERVICE=WCS&REQUEST=GetCapabilities&VERSION=2.0.0',
'gfm-collection':'https://stac.eodc.eu/api/v1/collections/GFM',
'gfm-search':'https://stac.eodc.eu/api/v1/search?collections=GFM&bbox=73,42,86,48&datetime=2024-06-01T00:00:00Z/2024-06-30T23:59:59Z&limit=5',
'glofas-catalog':'https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical?tab=download'}
def get(x):
 key,url=x
 try:
  r=requests.get(url,timeout=(20,90));p=B/(key+'.response');p.write_bytes(r.content)
  return dict(name=key,url=url,final_url=r.url,status=r.status_code,bytes=len(r.content),sha256=hashlib.sha256(r.content).hexdigest(),path=p.as_posix(),content_type=r.headers.get('Content-Type'))
 except Exception as e:return dict(name=key,url=url,error=str(e))
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(get,urls.items()))
(B/'endpoint-evidence.json').write_text(json.dumps({'retrieved_at':datetime.now(timezone.utc).isoformat(),'requests':rows},indent=2),encoding='utf8')
print(json.dumps(rows,indent=2))
