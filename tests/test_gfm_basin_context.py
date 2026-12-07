import numpy as np
from scripts.build_gfm_basin_context import screen, summarize_zone

def test_screen_excludes_reference_exclusion_advisory_and_unknown_quality():
 f=np.array([1,1,1,1,1,0,255],dtype='uint8');z=np.zeros(7,dtype='uint8');r=z.copy();r[1]=1;e=z.copy();e[2]=1;a=z.copy();a[3]=1;l=np.full(7,80,dtype='uint8');l[4]=255
 footprint,valid,flood,flagged=screen(f,r,e,l,a)
 assert valid.tolist()==[True,False,False,False,False,True,False]
 assert flood.tolist()==[True,False,False,False,False,False,False]
 assert footprint.sum()==6 and flagged.sum()==1

def test_unobserved_is_null_but_observed_no_flood_is_zero():
 inside=np.ones(2,dtype=bool);zero=np.zeros(2,dtype='uint16')
 row=summarize_zone('x',inside,zero,zero,zero,zero)
 assert row['flood_any_area_km2_sampled'] is None and row['flood_fraction_of_evaluable'] is None
 row=summarize_zone('x',inside,np.ones(2),np.ones(2),zero,zero)
 assert row['flood_any_area_km2_sampled']==0 and row['flood_fraction_of_evaluable']==0
