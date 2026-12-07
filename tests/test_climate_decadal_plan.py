import pytest
from scripts.plan_climate_decadal_bounded import build
def test_bounded_years_and_exact_names():
    plan={'stations':[{'station_id':'1','archive_name':'Exact','map_name':'Map'}]}
    controls={'stn_dc':{'Exact':{}},'syear_dc':{'2024':{},'2026':{}},'smonth_dc':{'1':{},'2':{}}}
    result=build(plan,controls,years=['2024'])
    assert len(result['requests'])==3
    assert all(r['inputs']['syear_dc']==['2024']for r in result['requests'])
    with pytest.raises(ValueError):build(plan,controls,years=['2030'])
    with pytest.raises(ValueError):build(plan,controls,codes=['2'])
    with pytest.raises(ValueError):build(plan,dict(controls,stn_dc={'Exact':{},'Map':{}}))
    ambiguous=build({'stations':plan['stations']+[dict(plan['stations'][0],station_id='2')]},controls)
    assert ambiguous['requests'][0]['inputs']['stn_dc']==['Exact']
    assert all(s['decadal_identity_status']=='AMBIGUOUS_SOURCE_NAME_QUARANTINE'for s in ambiguous['stations'])
