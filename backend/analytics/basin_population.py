"""Historical model population context, never automatic HPP exposure or causal impact."""
import math
import re
from .basin_coverage import publication


def basin_population(zone_id='ili-balkhash-full-basin',year=2020):
    if type(year) is not int or year not in (2010,2020):raise ValueError('Available population years: 2010, 2020')
    if not isinstance(zone_id,str) or not re.fullmatch(r'ili-balkhash-full-basin|407[0-9]{7}',zone_id):
        raise ValueError('Invalid L7 population zone')
    data=publication('ili_balkhash_population_manifest.json')
    result={'status':'unavailable','zone_id':zone_id,'year':year,'record':None,
        'unit':'modelled_people','exposure_inferred':False,'causal_inference_allowed':False}
    if data.get('schema_version')!='ili-balkhash-population/v1':return result
    boundary=(publication('ili-balkhash-full-scope.json').get('boundary') or {}).get('sha256')
    if not boundary or data.get('boundary_sha256')!=boundary:
        return {**result,'status':'geometry_mismatch'}
    records=data.get('records',[])
    pairs={(r.get('zone_id'),r.get('year')) for r in records}
    zones={z for z,_ in pairs};years=data.get('years',[])
    if (len(pairs)!=len(records) or len(records)!=data.get('zone_count',0)*len(data.get('years',[]))
            or len(zones)!=data.get('zone_count') or len(set(years))!=len(years)
            or pairs!={(z,y) for z in zones for y in years}):
        return {**result,'status':'incomplete_publication'}
    for row in records:
        value=row.get('estimated_population');fraction=row.get('observed_area_fraction')
        if ((value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<0))
                or type(fraction) not in (int,float) or not math.isfinite(fraction) or not 0<=fraction<=1
                or (fraction==0 and value is not None) or (fraction>0 and value is None)):
            return {**result,'status':'invalid_values'}
    selected=next((r for r in records if r['zone_id']==zone_id and r['year']==year),None)
    return {**result,'status':'ok' if selected else 'not_found','record':selected,
        'dataset':data.get('dataset'),'method':data.get('method'),'boundary_sha256':boundary,
        'sources':[{k:s.get(k) for k in ('url','sha256','year','country','license','dataset_doi','dataset_documentation')}
            for s in data.get('sources',[]) if s.get('year')==year],
        'limitations':data.get('limitations',[])}
