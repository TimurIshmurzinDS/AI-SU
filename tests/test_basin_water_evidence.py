from backend.analytics.basin_water_evidence import append_basin_water_evidence


class Reader:
    def rows(self, name, sql, params, **kwargs):
        assert params['id']=='lake'
        assert ':id' in sql and ':limit' in sql and kwargs['optional']
        if name=='basin_water_levels':
            return []
        if name=='basin_water_annual':
            return []
        return [dict(evidence_id='f',entity_id='lake',metric='signed_balance_residual',value_numeric=-3333,unit='million_m3',period_start='2025-01-01',period_end='2025-12-31',temporal_resolution='ANNUAL_REPORTED_BALANCE',spatial_scope='WHOLE_LAKE_BALANCE',evidence_basis='OFFICIAL_REPORTED_WATER_BALANCE',source_id='s',source_locator='p39',metadata_json='{"quality_flags":["NOT_CLOSED_BUDGET"]}',url='https://www.kazhydromet.kz/test.pdf',sha256='a'*64,retrieved_at='2026-11-04',publisher='Kazhydromet',document_title='Report')]


def test_append_preserves_units_nonclosure_and_safe_provenance():
    result={'records':[],'sources':[],'gaps':[]}
    append_basin_water_evidence(Reader(),result,'lake')
    r=result['records'][0]
    assert r['value']==-3333 and r['unit']=='million_m3'
    assert 'NOT_CLOSED_BUDGET' in r['limitations']
    assert r['metadata']['closed_water_budget_eligible'] is False
    assert r['provenance'][0]['source_locator']=='p39'
    assert result['sources'][0]['sha256']=='a'*64
    assert 'local_path' not in str(result)
