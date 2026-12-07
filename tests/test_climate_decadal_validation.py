import copy,json
from pathlib import Path
import pytest
from scripts.climate_decadal_validation import validate_source,calendar_period
BASE=Path('output/ecodata-kazhydromet-closure-20261118/climate/decadal-yearly-all42-v1')
def fixture():
    data=json.loads((BASE/'raw/2024-dd_2.json').read_text(encoding='utf-8'));proof=json.loads((BASE/'raw/2024-dd_2.json.proof.json').read_text(encoding='utf-8'));return data,proof,copy.deepcopy(proof['request'])
def test_actual_source_proof_and_tampering():
    data,proof,request=fixture();assert validate_source(data,proof,request)
    for mutate in [lambda d,p:p['request']['inputs'].update(syear_dc=['2025']),lambda d,p:d['source_inputs'].update(stn_dc=['Other']),lambda d,p:d.update(source_tab_label='wrong'),lambda d,p:d['transport'].update(output_generation_after=0),lambda d,p:d['native_shiny_data'][0].__setitem__(0,'wrong'),lambda d,p:d['info'].update(recordsTotal=0)]:
        d,p=copy.deepcopy(data),copy.deepcopy(proof);mutate(d,p)
        with pytest.raises(ValueError):validate_source(d,p,request)
def test_partial_and_future_calendar_windows():
    assert calendar_period(2024,2,'Мес')['source_period_end']=='2024-02-29'
    assert calendar_period(2026,11,'2д')['snapshot_period_status']=='PARTIAL_AT_SNAPSHOT'
    assert calendar_period(2026,11,'3д')['snapshot_period_status']=='FUTURE_SOURCE_PERIOD'
    assert not calendar_period(2026,11,'Мес')['eligible_as_complete_period']
