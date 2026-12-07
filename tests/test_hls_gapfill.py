import numpy as np
from scripts.build_hls_gapfill import choose_candidate, merge_missing, candidate_pool

def test_prioritizes_empty_zones_then_actual_missing_pixels():
    missing=np.array([True,True,True,True,False]);priority=np.array([True,False,False,False,False])
    candidates={'b':np.array([1,2,3]),'a':np.array([0,4])}
    assert choose_candidate(candidates,missing,priority)=='a'
    missing[0]=False
    assert choose_candidate(candidates,missing,priority)=='b'

def test_merge_never_changes_existing_or_accepts_invalid():
    old=np.array([.2,np.nan,np.nan],dtype='float32')
    values=np.array([.9,.4,.8],dtype='float32')
    result,take=merge_missing(old,values,np.array([True,True,False]))
    assert result[0]==old[0] and np.isclose(result[1],.4) and np.isnan(result[2])
    assert take.tolist()==[False,True,False]

def test_pool_excludes_existing_and_prefers_distinct_overpass_times():
    def item(i,t,c):return {'id':f'HLS.S30.T42ABC.{i}.v2.0','properties':{'datetime':f'2024-07-01T{t}:00Z','eo:cloud_cover':c},'assets':{x:{} for x in ['B03','B11','Fmask']}}
    a,b,c=item('a','06:00',0),item('b','06:00',1),item('c','06:10',2)
    assert {i['id'] for i in candidate_pool([b,c,a],set(),2)}=={a['id'],c['id']}
