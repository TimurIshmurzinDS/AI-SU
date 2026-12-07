import test from 'node:test';
import assert from 'node:assert/strict';
import {validateDrawProof} from '../scripts/persona_draw_proof.mjs';
const good=()=>({source_inputs:{x:'a'},rows:[[1]],info:{recordsDisplay:1},transport:{before_draw:2,request:{draw:3,length:-1},response:{draw:3,recordsFiltered:1},output_generation_before:0,output_generation_after:1}});
test('fresh matched complete draw only',()=>validateDrawProof(good(),{x:'a'}));
test('old complete frame cannot pass',()=>{const r=good();r.transport.response.draw=2;assert.throws(()=>validateDrawProof(r,{x:'a'}));});
test('unchanged render and input mismatch fail',()=>{const r=good();r.transport.output_generation_after=0;assert.throws(()=>validateDrawProof(r,{x:'a'}));assert.throws(()=>validateDrawProof(good(),{x:'b'}));});
