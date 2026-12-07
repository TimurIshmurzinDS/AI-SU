import test from 'node:test';
import assert from 'node:assert/strict';
import {personaRequests, assertInputs} from '../scripts/climate_closure_requests.mjs';
test('only exposed nonfuture periods and historical tables',()=>{
 const inv={tabs:[{id:'tab_01'},{id:'tab_spr_temp_01'}],controls:[
 {id:'syear_01',options:{2025:{},2026:{}}},{id:'smonth_01',options:{10:{},11:{},12:{}}},
 {id:'region_01',options:{ALL:{}}},{id:'region_spr_temp_01',options:{ALL:{}}}]};
 const r=personaRequests(inv,'2026-11-18');
 assert.equal(r.length,6);assert.ok(!r.some(x=>x.inputs.syear_01==='2026'&&x.inputs.smonth_01==='12'));
 assert.equal(r.at(-1).table,'spr_temp_01');
});
test('wrong request identity rejects instead of trusting empty table',()=>{
 assert.throws(()=>assertInputs({region_01:'ALL'},{region_01:'KZ-ALM'}));
 assert.doesNotThrow(()=>assertInputs({region_01:'ALL'},{region_01:'ALL'}));
});
test('annual ALL source bug is bypassed with exposed basin regions',()=>{
 const inv={tabs:[{id:'tab_ej_01'}],controls:[{id:'syear_ej_01',options:{2024:{}}},{id:'region_ej_01',options:{ALL:{},'KZ-ALM':{},'KZ-ZHE':{}}}]};
 assert.deepEqual(personaRequests(inv,'2026-11-18').map(x=>x.inputs.region_ej_01),['KZ-ALM','KZ-ZHE']);
});
