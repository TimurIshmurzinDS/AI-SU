import numpy as np
from scripts.audit_gfm_missingness import classify_native

def test_overlapping_qa_reasons_do_not_become_dry_or_valid():
    f=np.array([255,0,1,1,1,1],dtype='uint8')
    r=np.array([255,0,1,0,0,0],dtype='uint8')
    e=np.array([255,0,1,0,0,0],dtype='uint8')
    l=np.array([255,80,80,255,80,80],dtype='uint8')
    a=np.array([255,0,3,0,2,0],dtype='uint8')
    row=classify_native(f,r,e,l,a)
    assert row['footprint']==5 and row['evaluable']==2 and row['flood']==1
    assert row['reference_nonzero']==1 and row['exclusion_nonzero']==1
    assert row['likelihood_invalid']==1 and row['advisory_nonzero']==2
    assert sum(row['advisory_classes'].values())==5
