from scripts.clean_climate_decadal import headers,typed_cell
def test_spanning_source_headers():
    assert headers('<thead><tr><th rowspan="2">Station</th><th colspan="2">Wind</th></tr><tr><th>Mean</th><th>Max</th></tr></thead>')==[['Station'],['Wind','Mean'],['Wind','Max']]
def test_source_codes_missing_and_physical_review():
    assert typed_cell('  ','Ветер, м/с')['value']is None
    assert typed_cell('0','Ветер, м/с')['value']==0
    assert typed_cell('999','Относ. влажн. проц.')['status'].startswith('REVIEW_')
    assert typed_cell('99','Характ. облачн. шифр')['category_code']=='99'
    assert typed_cell('-','Характ. облачн. шифр')['category_code']is None
    assert typed_cell('-0.2','Температура, град.')['value']==-.2
