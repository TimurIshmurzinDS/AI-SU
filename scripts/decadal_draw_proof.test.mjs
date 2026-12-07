import test from 'node:test';
import assert from 'node:assert/strict';
import {validateDrawProof} from './persona_draw_proof.mjs';
import {validateDecadalProof} from './decadal_client_proof.mjs';
import {validateDecadalProof as validateV2} from './decadal_client_proof_v2.mjs';
const result=()=>({source_inputs:{station:['Exact'],year:['2024']},rows:[[1]],info:{recordsDisplay:1},transport:{request:{draw:4,length:-1},response:{draw:4,recordsFiltered:1},before_draw:3,output_generation_before:2,output_generation_after:3}});
test('fresh complete generation accepted',()=>validateDrawProof(result(),{station:['Exact'],year:['2024']}));
test('stale, partial, wrong identity and mismatched draws rejected',()=>{
 for(const change of [r=>r.transport.output_generation_after=2,r=>r.transport.response.draw=3,r=>r.transport.request.length=10,r=>r.transport.response.recordsFiltered=2,r=>r.source_inputs.station=['Other']]){
  const r=result();change(r);assert.throws(()=>validateDrawProof(r,{station:['Exact'],year:['2024']}));
 }
});
test('multiselect order is irrelevant but membership remains exact',()=>{
 const r={source_inputs:{year:['2024','2023']},rows:[['A',2024]],native_shiny_data:[['A'],[2024]],info:{recordsTotal:1,recordsDisplay:1},transport:{mode:'CLIENT_SHINY_EMBEDDED',server_side:false,ajax:null,before_draw:1,draw_after:2,output_generation_before:1,output_generation_after:2}};
 validateV2(r,{year:['2023','2024']});
 assert.throws(()=>validateV2(r,{year:['2024','2025']}));
});
test('client-side data must equal fresh native Shiny columns',()=>{
 const r={source_inputs:{year:['2024']},rows:[['A',2024]],native_shiny_data:[['A'],[2024]],info:{recordsTotal:1,recordsDisplay:1},transport:{mode:'CLIENT_SHINY_EMBEDDED',server_side:false,ajax:null,before_draw:1,draw_after:2,output_generation_before:1,output_generation_after:2}};
 validateDecadalProof(r,{year:['2024']});
 r.rows[0][1]=2023;assert.throws(()=>validateDecadalProof(r,{year:['2024']}));
});
