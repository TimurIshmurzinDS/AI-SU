import numpy as np
import pytest
from scripts import build_basin_geoai_rasters as baseline
from scripts import build_basin_additional_rasters as additional
from scripts import build_basin_water_indices as optical


@pytest.mark.parametrize('module,args',[(baseline,('dem',)),(additional,('nasadem',)),(optical,('landsat',))])
def test_new_scope_requires_isolated_output_before_any_io(module,args):
    with pytest.raises(ValueError,match='output'):
        module.run(*args,scope_manifest='nonexistent-new-scope.json')


def test_summary_retains_explicit_residual_and_scope_identity():
    rows=baseline.summarize(np.array([[100.,200.]]),np.array([[1,2]]),
        ['123','balkhash-alakol-kz-v1:management-residual'],'dem',-9999,
        aggregate_id='balkhash-alakol-kz-v1-basin')
    assert [r['zone_id'] for r in rows]==['balkhash-alakol-kz-v1-basin','123','balkhash-alakol-kz-v1:management-residual']
    assert rows[2]['mean_elevation_m']==200.
