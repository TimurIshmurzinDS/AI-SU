import assert from "node:assert/strict";
import test from "node:test";
import {contextLabel,contextValue,contextSourcePeriod} from "./contextLabels.ts";
test("native GFM sample zero does not imply no flood across the zone",()=>{
 assert.equal(contextLabel({metric:"gfm_native_sample_flood_fraction"}),"Доля затопления в выборке GFM 20 м");
 assert.equal(contextLabel({metric:"gfm_native_valid_area_fraction"}),"Доля площади зоны в выборке GFM 20 м");
 assert.equal(contextValue({value_numeric:0,unit:"fraction"}),"0 %");
 assert.equal(contextValue({value_numeric:null,unit:"fraction"}),"—");
});
test("native partial optical samples remain distinct from whole-zone composites",()=>{
 assert.equal(contextLabel({metric:"native_valid_sample_mndwi"}),"MNDWI выборки Landsat 30 м");
 assert.equal(contextLabel({metric:"native_valid_area_fraction"}),"Доля площади с пригодными пикселями Landsat 30 м");
 assert.equal(contextValue({metric:"native_valid_area_fraction",value_numeric:0.0002921175339,unit:"fraction"}),"0,03 %");
});
test("context preserves source distinction and formats fractions without mutating values",()=>{
 const row={metric:"intersecting_building_footprints",source_url:"https://github.com/microsoft/GlobalMLBuildingFootprints",value_numeric:0.123456,unit:"fraction"};
 assert.match(contextLabel(row),/Microsoft/);
 assert.match(contextLabel({...row,source_url:"https://huggingface.co/datasets/zhu-xlab/GBA.ODbLPolygon"}),/Global Building Atlas/);
 assert.equal(contextValue(row),"12,35 %"); assert.equal(row.value_numeric,0.123456);
 assert.equal(contextLabel({metric:"lc_80_sample_km2"}),"Площадь: постоянные водоёмы");
 assert.equal(contextValue({value_numeric:null}),"—");
});
test("periodic water context identifies dataset and actual period, keeping percentages distinct from fractions",()=>{
 assert.equal(contextSourcePeriod({metadata:{dataset_label:"Esri",period_start:"2023-01-01",period_end:"2023-12-31"}}),"Esri · 2023 год");
 assert.equal(contextSourcePeriod({metadata:{dataset_label:"HLS",period_start:"2024-05-01",period_end:"2024-05-15"}}),"HLS · 01.05.2024 — 15.05.2024");
 assert.equal(contextSourcePeriod({}),"");
 assert.equal(contextValue({value_numeric:85,unit:"percent"}),"85 %");
 assert.equal(contextLabel({metric:"esri_class_1_area_km2_sampled"}),"Площадь Esri: водоёмы");
 assert.equal(contextLabel({metric:"mndwi_mean"}),"Средний водный индекс MNDWI");
});
