import test from 'node:test';
import assert from 'node:assert/strict';
import { riverSeries, displayRiverUnit } from './model.ts';
const row=(year,month,value,extra={})=>({entity_id:'s1',parameter_name:'discharge',unit:'m3/s',year,month,average_value:value,valid_days:value===null?0:20,expected_days:31,conflicting_days:0,...extra});
const content=rows=>({demand:{intent:'RIVER_WATER_STATISTICS'},evidence:{river:{entity_id:'r1'},stations:[{station_entity_id:'s1',station_name:'Post 1'}],monthly_statistics:rows}});
test('preserves zero/null and inserts missing months without interpolation',()=>{
 const s=riverSeries(content([row(2024,1,0),row(2024,3,null)]));
 assert.equal(s.length,1);assert.deepEqual(s[0].rows.map(r=>r.average_value),[0,null,null]);
 assert.equal(s[0].rows[1].month_label,'2024-02');assert.equal(s[0].rows[1].expected_days,29);
});
test('keeps parameter/unit separate and rejects unlinked stations',()=>{
 const s=riverSeries(content([row(2024,1,1),row(2024,1,2,{parameter_name:'water_level',unit:'cm'}),row(2024,1,3,{entity_id:'foreign'})]));
 assert.equal(s.length,2);assert.ok(s.every(g=>g.station_id==='s1'));
});
test('duplicate same-month rows fail closed rather than average',()=>{
 assert.deepEqual(riverSeries(content([row(2024,1,1),row(2024,1,2)])),[]);
});
test('SQL Decimal serialization is displayed without treating empty text as zero',()=>{
 const s=riverSeries(content([row(2024,1,1,{minimum_value:'0.00',maximum_value:'2.50'})]));
 assert.equal(s[0].rows[0].minimum_value,0);assert.equal(s[0].rows[0].maximum_value,2.5);
});
test('Russian display units preserve unknown source units',()=>{
 assert.equal(displayRiverUnit('m3/s'),'м³/с');assert.equal(displayRiverUnit('cm'),'см');
 assert.equal(displayRiverUnit('source-unit'),'source-unit');
});
