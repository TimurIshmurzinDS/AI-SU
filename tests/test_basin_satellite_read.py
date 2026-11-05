import json
import pytest
from sqlalchemy import create_engine,text
from backend.analytics.basin_satellite import basin_satellite


def test_reference_only_series_stays_unassigned_and_scrubs_paths():
    db=create_engine('sqlite://')
    with db.begin() as c:
        c.execute(text('CREATE TABLE reviewed_basin_satellite_month(scope_id TEXT,reference_feature_id TEXT,job_id TEXT,month TEXT,canonical_entity_id TEXT,metadata_json TEXT)'))
        for ref,month in [('HydroLAKES:135','2026-06'),('HydroLAKES:171603','2026-09')]:
            c.execute(text('INSERT INTO reviewed_basin_satellite_month VALUES(:scope,:ref,:job,:month,NULL,:meta)'),
                {'scope':'ili-balkhash-connected-v1','ref':ref,'job':'job-'+month,'month':month,
                 'meta':json.dumps({'published_month':{'water_area_km2':2,'valid_pixel_fraction':.8,
                     'water_area_lower_km2':2,'water_area_upper_km2':3,'path':'private'},
                     'archive_path':'secret','scientific_validation':'COMPUTED_UNVALIDATED',
                     'selected_sources':[{'scene_id':'s','source_url':'https://example.org/s','selected_pixels':2}]})})
    result=basin_satellite(reference_feature_id='HydroLAKES:171603',engine=db)
    assert result['count']==1 and result['months'][0]['canonical_entity_id'] is None
    assert result['months'][0]['metrics']['water_area_km2']==2
    assert 'private' not in json.dumps(result) and 'secret' not in json.dumps(result)
    assert result['months'][0]['sources'][0]['selected_pixels']==2


def test_satellite_read_bounds_and_invalid_references():
    for kwargs in ({'limit':101},{'offset':-1},{'reference_feature_id':'../file'}):
        with pytest.raises(ValueError):basin_satellite(engine=create_engine('sqlite://'),**kwargs)
