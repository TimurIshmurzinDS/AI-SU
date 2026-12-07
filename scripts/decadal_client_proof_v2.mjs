import {validateDrawProof} from './persona_draw_proof.mjs';
export function validateDecadalProof(result,inputs){
 if(result.transport.mode!=='CLIENT_SHINY_EMBEDDED')return validateDrawProof(result,inputs);
 const t=result.transport;
 for(const[k,v]of Object.entries(inputs))if(JSON.stringify(Array.isArray(v)?[...result.source_inputs[k]].sort():result.source_inputs[k])!==JSON.stringify(Array.isArray(v)?[...v].sort():v))throw Error('Source input mismatch');
 if(t.server_side!==false||t.ajax!==null||t.output_generation_after<=t.output_generation_before||t.draw_after<=t.before_draw)throw Error('Unproven client generation');
 const columns=result.native_shiny_data;
 if(!Array.isArray(columns)||!columns.length||columns.some(c=>c.length!==columns[0].length))throw Error('Invalid native columns');
 const rows=columns[0].map((_,i)=>columns.map(c=>c[i]));
 if(JSON.stringify(rows)!==JSON.stringify(result.rows)||rows.length!==result.info.recordsTotal||rows.length!==result.info.recordsDisplay)throw Error('Client/native source data mismatch');
 if(inputs.stn_dc)for(const row of rows){
  if(!inputs.stn_dc.includes(row[0])||!inputs.syear_dc.includes(String(row[1]))||!inputs.smonth_dc.includes(String(row[2])))throw Error('Native row outside requested station/year/month');
 }
}
