from scripts.plan_persona_station_corrections import resolve_option

def test_exact_identity_and_region_not_fuzzy():
    names={'one':{'1'},'same':{'2','3'}};stations={'1':{},'2':{}}
    assert resolve_option('one',None,names,stations,{})[0]=='1'
    assert resolve_option('on',None,names,stations,{})[0] is None
    assert resolve_option('same',None,names,stations,{})[0] is None
    assert resolve_option('same','region',names,stations,{'region':{'2':{}}})[0]=='2'
