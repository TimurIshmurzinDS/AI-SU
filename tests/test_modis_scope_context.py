import pytest
from scripts.ingest_modis_scope_context import zone_rows, reference_id


def test_management_residual_never_claims_hydrobasins_identity():
    assert reference_id('4070230950')=='HydroBASINS:4070230950'
    assert reference_id('balkhash-alakol-kz-v1:management-residual')=='balkhash-alakol-kz-v1:management-residual'


def test_exact_zone_matrix_excludes_only_named_aggregate():
    rows=[{'zone_id':'1'},{'zone_id':'residual'},{'zone_id':'scope-basin'}]
    assert len(zone_rows(rows,{'1','residual'},'scope-basin'))==2
    for invalid in (rows+[{'zone_id':'1'}],rows[:-2],rows+[{'zone_id':'foreign'}]):
        with pytest.raises(ValueError):zone_rows(invalid,{'1','residual'},'scope-basin')
