import pytest
from scripts.verify_climate_scope_additions import exact_fields


def test_exact_numeric_metadata_and_nulls():
    expected={'value_numeric':0.0,'unit':'mm','canonical_metadata':{'source_value':'0'}}
    exact_fields({**expected,'value_text':None},expected)
    for changes in ({'value_numeric':None},{'unit':'cm'},{'canonical_metadata':{'source_value':'NA'}}):
        with pytest.raises(ValueError,match='Exact persisted'):
            exact_fields({**expected,**changes},expected)
