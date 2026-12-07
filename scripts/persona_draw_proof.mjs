export function validateDrawProof(result, inputs) {
  for(const [key,value] of Object.entries(inputs)) if(String(result.source_inputs[key])!==String(value)) throw Error('Source input mismatch');
  const t=result.transport;
  if(!t || t.request.draw!==t.response.draw || t.request.draw<=t.before_draw || t.request.length!==-1) throw Error('Not a fresh matched full-table draw');
  if(result.rows.length!==Number(t.response.recordsFiltered)||result.rows.length!==result.info.recordsDisplay) throw Error('Incomplete fresh response');
  if(t.output_generation_after<=t.output_generation_before) throw Error('No fresh Shiny table render');
}
