import numpy as np
from scripts.ingest_basin_population import aggregate_population


def test_population_is_count_per_cell_not_density_and_nodata_is_not_zero():
    labels=np.array([[1,1,2],[2,3,3]])
    values=np.array([[10.,20.,0.],[500.,100.,100.]])
    valid=np.array([[True,True,True],[False,False,False]])
    result=aggregate_population(values,valid,labels,np.array([2.,3.]),3)
    assert result[1]['estimated_population']==30
    assert result[2]['estimated_population']==0
    assert result[2]['observed_area_fraction']==2/5
    assert result[3]['estimated_population'] is None


def test_subbasins_sum_to_full_basin_without_counting_outside_cells():
    labels=np.array([[0,1,2]])
    result=aggregate_population(np.array([[999.,2.,3.]]),np.ones((1,3),bool),labels,np.ones(1),2)
    assert sum(r['estimated_population'] or 0 for r in result[1:])==5
