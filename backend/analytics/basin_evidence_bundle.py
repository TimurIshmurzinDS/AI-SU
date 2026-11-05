"""Join a reviewed spatial/month key while retaining each layer's observation semantics."""
import re
from .basin_coverage import publication, _climate_status
from .basin_jrc import basin_jrc
from .basin_population import basin_population


def basin_evidence_bundle(zone_id, month, population_year=2020):
    if not isinstance(zone_id,str) or not re.fullmatch(r'ili-balkhash-full-basin|407[0-9]{7}',zone_id):
        raise ValueError('Invalid reviewed basin zone')
    if not isinstance(month,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',month):
        raise ValueError('Invalid calendar month')
    baseline=basin_population(zone_id,population_year)
    boundary=(publication('ili-balkhash-full-scope.json').get('boundary') or {}).get('sha256')
    climate=publication('ili_balkhash_precipitation.json')
    state=_climate_status(climate,boundary)
    record=next((r for r in climate.get('observations',[]) if r.get('zone_id')==zone_id and r.get('month')==month),None) if state=='available' else None
    precipitation={'status':('ok' if record else 'period_or_zone_not_available') if state=='available' else state,
        'record':record,'unit':'mm/month','boundary_sha256':climate.get('geometry_sha256'),
        'sources':[s for s in climate.get('sources',[]) if s.get('month')==month] if record else []}
    water=basin_jrc(zone_id=zone_id,month=month,limit=1) if '2022-01'<=month<='2024-12' else {
        'status':'outside_published_historical_period','rows':[]}
    if water.get('status')=='ok':
        if any((r.get('provenance') or {}).get('boundary_sha256')!=boundary for r in water.get('rows',[])):
            water={'status':'geometry_mismatch','rows':[]}
        elif not water.get('rows'):water={**water,'status':'period_or_zone_not_available'}
    gaps=[]
    for name,layer in [('water',water),('precipitation',precipitation),('population_baseline',baseline)]:
        if layer.get('status')!='ok':gaps.append({'layer':name,'status':layer.get('status')})
    if any(r.get('quality_state')=='NO_OBSERVATIONS' for r in water.get('rows',[])):
        gaps.append({'layer':'water','status':'NO_OBSERVATIONS'})
    if record is not None and record.get('valid_area_fraction')==0:
        precipitation['status']='NO_OBSERVATIONS'
        gaps.append({'layer':'precipitation','status':'NO_OBSERVATIONS'})
    if baseline.get('status')=='ok' and (baseline.get('record') or {}).get('observed_area_fraction')==0:
        baseline={**baseline,'status':'NO_OBSERVATIONS'}
        gaps.append({'layer':'population_baseline','status':'NO_OBSERVATIONS'})
    return {'zone_id':zone_id,'month':month,'boundary_sha256':boundary,
        'join_method':'EXACT_REVIEWED_ZONE_ID_AND_CALENDAR_MONTH',
        'water':water,'precipitation':precipitation,'population_baseline':baseline,'gaps':gaps,
        'population_temporal_alignment':'HISTORICAL_BASELINE_DIFFERENT_VINTAGE',
        'causal_inference_allowed':False,'hydropower_potential_computed':False,
        'limitations':['Spatial and calendar alignment does not prove causal effects.',
            'Population baseline is not a count of people affected by a plant.',
            'Water area and precipitation cannot substitute for turbine discharge and net head.']}
