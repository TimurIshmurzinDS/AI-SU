"""Read-only acceptance checks against reviewed publications and the local DWH."""
from __future__ import annotations
import json
from collections import Counter
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.analytics.basin_coverage import basin_coverage,basin_boundary,full_basin_hpp_inventory,publication
from backend.analytics.basin_reference import basin_reference


def main():
    result=basin_coverage()
    inventory=full_basin_hpp_inventory()
    climate=publication('ili_balkhash_precipitation.json')
    assert basin_boundary()['type']=='FeatureCollection'
    assert len(inventory['entities'])==26
    assert sum(row['country_code']=='CN' for row in inventory['entities'])==3
    assert result['precipitation']['status']=='available'
    assert len(climate['sources'])==21 and len(climate['zones'])==194
    assert len(climate['observations'])==4074
    assert min(s['month'] for s in climate['sources'])=='2025-01'
    assert max(s['month'] for s in climate['sources'])=='2026-09'
    reference_counts={}
    for kind,count in {'subbasin_l7':193,'subbasin_l12':3184,'river_reach':19408,'lake_polygon':730,'reservoir_polygon':1}.items():
        layer=basin_reference(feature_type=kind,limit=1)
        assert layer['status']=='ok' and layer['count']==count
        assert layer['features'][0]['properties']['boundary_sha256']==climate['geometry_sha256']
        reference_counts[kind]=count
    water_count=sum(row['records'] for row in result['water_resource_evidence'])
    hpp_count=sum(row['records'] for row in result['hpp_evidence'])
    assert water_count==280 and hpp_count==49
    assert not result['coverage']['unavailable_sections']
    assert not result['coverage']['optional_unavailable_sections']
    summary={'status':'PASS','boundary_sha256':climate['geometry_sha256'],
        'canonical_entity_counts':result['canonical_entity_counts'],'reference_counts':reference_counts,
        'reviewed_hpp_records':26,'china_hpp_records':3,'hpp_source_facts':hpp_count,'water_source_facts':water_count,
        'precipitation':{'months':21,'zones':194,'observations':4074,'first_month':'2025-01','last_month':'2026-09',
            'minimum_valid_area_fraction':min(r['valid_area_fraction'] for r in climate['observations']),
            'status_counts':dict(Counter(r['status'] for r in climate['observations']))},
        'observational_coverage_complete':False,'gaps':result['gaps'],
        'limitations':['This verifies the dated reviewed publication, not complete plant enumeration or monitoring.',
            'Precipitation is a grid estimate, not discharge; source facts are not causal effects.']}
    path=ROOT/'docs/reports/2026-11-04-full-basin-acceptance.json'
    path.write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':main()
