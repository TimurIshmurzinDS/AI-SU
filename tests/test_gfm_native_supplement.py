import pytest
import numpy as np
from scripts.ingest_gfm_native_supplement import statistics
from scripts.build_gfm_basin_context import screen


def test_zero_is_observed_only_on_positive_valid_area():
    assert statistics([0,0],[2,3],100)==(0,0.05)


def test_weighted_sample():
    assert statistics([1,0],[2,3],100)==(0.4,0.05)


@pytest.mark.parametrize('v,w,a',[([],[],100),([0],[0],100),([2],[1],100),([0],[101],100),([0],[1],0)])
def test_invalid_samples_fail(v,w,a):
    with pytest.raises(ValueError):statistics(v,w,a)


@pytest.mark.parametrize('index,value',[(0,255),(1,1),(2,1),(3,255),(4,1)])
def test_each_source_qa_exclusion_prevents_observed_zero(index,value):
    bands=[np.array([0]),np.array([0]),np.array([0]),np.array([14]),np.array([0])]
    bands[index][0]=value
    _,valid,flood,_=screen(*bands)
    assert not valid[0] and not flood[0]
    with pytest.raises(ValueError):statistics(flood[valid],np.ones(int(valid.sum())),100)
