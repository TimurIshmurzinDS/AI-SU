import numpy as np
import pytest
from scripts.ingest_basin_jrc import accumulate_classes,month_urls,apply_month,validate_grid


def test_no_observation_is_not_dry_water_or_valid_area():
    labels=np.array([[1,1,1],[2,2,0]])
    values=np.array([[0,1,2],[2,255,2]],dtype='uint8')
    sums=accumulate_classes(values,labels,np.array([2.,3.]),values!=255,2)
    assert sums['grid'].tolist()==[0,6,6]
    assert sums['valid'].tolist()==[0,4,3]
    assert sums['water'].tolist()==[0,2,3]
    assert sums['unknown'].tolist()==[0,2,3]


def test_unknown_unmasked_class_rejected():
    with pytest.raises(ValueError,match='class'):
        accumulate_classes(np.array([[4]]),np.array([[1]]),np.array([1.]),np.array([[True]]),1)


def test_official_month_and_tile_allowlist():
    urls=month_urls('2024-01')
    assert len(urls)==2 and urls[0].endswith('monthlyhistory_70E_50N_v1_5_2024_01.tif')
    with pytest.raises(ValueError):month_urls('2026-01')
    with pytest.raises(ValueError):month_urls('../2024')


def test_additive_month_is_idempotent_and_refuses_changed_values():
    from sqlalchemy import create_engine,text
    db=create_engine('sqlite://')
    row={'zone_id':'zone','month':'2024-01','grid_area_km2':10.,'observed_area_km2':0.,
        'no_observation_area_km2':10.,'observed_water_area_km2':None,'observed_dry_area_km2':None,'observed_area_fraction':0.}
    payload={'records':[row],'method':'test'}
    apply_month(payload,db);apply_month(payload,db)
    with db.connect() as c:assert c.execute(text('SELECT count(*) FROM reviewed_basin_jrc_month')).scalar_one()==1
    row['observed_water_area_km2']=1
    with pytest.raises(ValueError,match='overwrite'):apply_month(payload,db)
    db.dispose()


def test_non_native_resampled_grid_rejected():
    from types import SimpleNamespace
    from rasterio.transform import from_origin
    from rasterio.crs import CRS
    src=SimpleNamespace(crs=CRS.from_epsg(4326),count=1,dtypes=['uint8'],width=20000,height=20000,
        transform=from_origin(70,50,.0005,.0005),bounds=(70,40,80,50))
    with pytest.raises(ValueError,match='grid'):validate_grid(src,'70E_50N')


def test_month_loader_keeps_requested_scope_separate():
    from sqlalchemy import create_engine,text
    db=create_engine('sqlite://')
    row={'zone_id':'4070000000','month':'2024-01','grid_area_km2':1.,'observed_area_km2':0.,
         'no_observation_area_km2':1.,'observed_water_area_km2':None,'observed_dry_area_km2':None,'observed_area_fraction':0.}
    apply_month({'scope_id':'ili-balkhash-connected-v1','records':[row]},db)
    apply_month({'scope_id':'balkhash-alakol-kz-v1','records':[row]},db)
    with db.connect() as c:
        assert set(c.execute(text('SELECT scope_id FROM reviewed_basin_jrc_month')).scalars())=={'ili-balkhash-connected-v1','balkhash-alakol-kz-v1'}
