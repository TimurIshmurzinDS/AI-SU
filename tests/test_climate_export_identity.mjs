import test from 'node:test';import assert from 'node:assert/strict';
import {validateInputs} from '../scripts/climate_export_identity.mjs';
const inputs={station:['123'],dates:['1900-01-01','2026-11-17'],parameters:['a','b'],type:'dd'};
test('accepts exact request identity',()=>assert.doesNotThrow(()=>validateInputs(inputs,'123',['1900-01-01','2026-11-17'],['b','a'])));
test('rejects stale cached dates or parameter subsets',()=>{
 assert.throws(()=>validateInputs(inputs,'123',['2000-01-01','2026-11-17'],['a','b']));
 assert.throws(()=>validateInputs(inputs,'123',inputs.dates,['a']));
});
