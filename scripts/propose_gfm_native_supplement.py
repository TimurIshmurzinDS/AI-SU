"""Prepare review-only GFM native valid cell proposals; never import or alter grids."""
import json, sys
from pathlib import Path
import numpy as np
import rasterio
from rasterio.windows import Window
from rasterio.features import geometry_mask
from shapely.geometry import shape,Polygon,mapping
from shapely.ops import transform
from pyproj import Transformer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.audit_gfm_missingness import OUT,FOLDER,digest,BANDS
from scripts.build_gfm_basin_context import screen

def cell_overlap(row,col,grid,zone,project):
    cell=Polygon([grid*(col,row),grid*(col+1,row),grid*(col+1,row+1),grid*(col,row+1)])
    return transform(project,cell.intersection(zone)).area

def main():
    audit=json.loads((OUT/'audit.json').read_text());m=json.loads((FOLDER/'manifest.json').read_text())
    assert digest(FOLDER/'manifest.json')==audit['input_proof']['manifest_sha256']
    zonespath=ROOT/'output/basin-coverage/ili-balkhash-connected-subbasins-l7.geojson'
    assert digest(zonespath)==audit['input_proof']['zones_sha256']
    zones={str(f['properties']['HYBAS_ID']):shape(f['geometry']) for f in json.loads(zonespath.read_text())['features']}
    index={(s['item_id'],s['band']):s for s in m['sources']};proposals=[]
    for row in audit['zones']:
        eligible=[r for r in row['native_scene_windows'] if r['evaluable']]
        if not eligible:continue
        # A single-scene proposal, not a multi-date union or monthly zone estimate.
        choice=max(eligible,key=lambda r:(r['evaluable'],r['datetime'],r['item_id']))
        sources=[index[(choice['item_id'],b)] for b in BANDS];arrays=[]
        for s in sources:
            assert digest(ROOT/s['path'])==s['sha256']
            with rasterio.open(ROOT/s['path']) as src:
                arrays.append(src.read(1,window=Window(*choice['window'])))
                grid=src.transform;localgrid=src.window_transform(Window(*choice['window']));crs=src.crs
        zone=transform(Transformer.from_crs(4326,crs,always_xy=True).transform,zones[row['zone_id']])
        inside=geometry_mask([mapping(zone)],out_shape=arrays[0].shape,transform=localgrid,invert=True)
        _,valid,flood,_=screen(*arrays);valid&=inside
        assert int(valid.sum())==choice['evaluable']
        equalarea=Transformer.from_crs(crs,6933,always_xy=True).transform
        cells=[]
        for rr,cc in zip(*np.where(valid)):
            r=int(rr+choice['window'][1]);c=int(cc+choice['window'][0]);area=cell_overlap(r,c,grid,zone,equalarea)
            cells.append({'row':r,'col':c,'overlap_area_m2':area,'flood':int(flood[rr,cc]),'qa_values':dict(zip(BANDS,[int(a[rr,cc]) for a in arrays]))})
        area=sum(c['overlap_area_m2'] for c in cells);zonearea=transform(Transformer.from_crs(4326,6933,always_xy=True).transform,zones[row['zone_id']]).area
        proposals.append({'zone_id':row['zone_id'],'acquisition_datetime':choice['datetime'],'item_id':choice['item_id'],'valid_native_pixels':len(cells),'valid_overlap_area_m2':area,'zone_area_m2':zonearea,'valid_area_fraction_of_zone':area/zonearea,'flood_fraction_of_valid_overlap':sum(c['overlap_area_m2']*c['flood'] for c in cells)/area,'source_crs':str(crs),'source_affine':list(grid),'cells':cells,'sources':sources})
    edge_audits=[]
    # Explicitly check boundary-only native cells in the five smallest empty zones.
    for row in audit['zones']:
        if row['published_300m']['grid_pixels']>100:continue
        edge={'zone_id':row['zone_id'],'scene_windows_checked':0,'boundary_cell_incidences':0,'valid_boundary_cells':[]}
        for choice in row['native_scene_windows']:
            sources=[index[(choice['item_id'],b)] for b in BANDS];arrays=[]
            for s in sources:
                assert digest(ROOT/s['path'])==s['sha256']
                with rasterio.open(ROOT/s['path']) as src:
                    arrays.append(src.read(1,window=Window(*choice['window'])))
                    grid=src.transform;localgrid=src.window_transform(Window(*choice['window']));crs=src.crs
            zone=transform(Transformer.from_crs(4326,crs,always_xy=True).transform,zones[row['zone_id']])
            kwargs=dict(out_shape=arrays[0].shape,transform=localgrid,invert=True)
            centres=geometry_mask([mapping(zone)],**kwargs)
            touched=geometry_mask([mapping(zone)],all_touched=True,**kwargs)
            boundary=touched&~centres;edge['boundary_cell_incidences']+=int(boundary.sum());edge['scene_windows_checked']+=1
            _,valid,flood,_=screen(*arrays);valid&=boundary
            project=Transformer.from_crs(crs,6933,always_xy=True).transform
            for rr,cc in zip(*np.where(valid)):
                r=int(rr+choice['window'][1]);c=int(cc+choice['window'][0]);area=cell_overlap(r,c,grid,zone,project)
                if area>0:edge['valid_boundary_cells'].append({'item_id':choice['item_id'],'row':r,'col':c,'overlap_area_m2':area,'flood':int(flood[rr,cc])})
        edge_audits.append(edge)
    from collections import Counter
    reference_audits=[]
    for row in audit['zones']:
        if not row['scene_cell_totals'].get('footprint'):continue
        classes=Counter()
        for choice in row['native_scene_windows']:
            if not choice['footprint']:continue
            arrays=[]
            for band in BANDS[:2]:
                with rasterio.open(ROOT/index[(choice['item_id'],band)]['path']) as src:
                    arrays.append(src.read(1,window=Window(*choice['window'])))
                    localgrid=src.window_transform(Window(*choice['window']));crs=src.crs
            zone=transform(Transformer.from_crs(4326,crs,always_xy=True).transform,zones[row['zone_id']])
            inside=geometry_mask([mapping(zone)],out_shape=arrays[0].shape,transform=localgrid,invert=True)
            values=arrays[1][inside&(arrays[0]!=255)]
            classes.update({str(k):int(v) for k,v in zip(*np.unique(values,return_counts=True))})
        assert sum(classes.values())==row['scene_cell_totals']['footprint']
        reference_audits.append({'zone_id':row['zone_id'],'reference_class_scene_cell_counts':dict(classes)})
    result={'status':'PROPOSAL_ONLY_NOT_IMPORTED','audit_sha256':digest(OUT/'audit.json'),'script_sha256':digest(__file__),'proposals':proposals,'tiny_zone_boundary_audits':edge_audits,'reference_class_audits':reference_audits,'limitations':['One selected acquisition per zone; not whole-zone or monthly flood area.','Candidates use native cell centres inside the zone and exact clipped cell areas. Additional boundary-only cell checks cover the five zones with at most100 published grid cells; larger-zone boundary-only cells are not claimed audited.','Source QA unchanged, permanent/reference water excluded; zero flood on valid cells does not mean no flood elsewhere.','No DWH or published 300 m products modified.']}
    (OUT/'native-supplement-proposal.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    print(json.dumps([{k:r[k] for k in ('zone_id','valid_native_pixels','valid_area_fraction_of_zone')} for r in proposals]))

if __name__=='__main__':main()
