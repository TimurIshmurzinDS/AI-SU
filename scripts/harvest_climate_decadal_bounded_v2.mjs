// New immutable namespace; old acquisition receipts are never overwritten.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {readFile,writeFile,mkdir,link,unlink,appendFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {validateDecadalProof as validateDrawProof} from './decadal_client_proof_v2.mjs';
const ROOT=path.resolve(import.meta.dirname,'..');
const arg=k=>{const i=process.argv.indexOf(k);return i<0?null:process.argv[i+1]};
const planPath=path.resolve(ROOT,arg('--plan')||'output/ecodata-kazhydromet-closure-20261118/climate/decadal-bounded-v1/request-plan.json');
const OUT=path.dirname(planPath),URL='http://ecodata.kz:3838/dm_climat_ru/';
const planBytes=await readFile(planPath),plan=JSON.parse(planBytes);
const sha=b=>createHash('sha256').update(b).digest('hex');
for(const proof of plan.source_proofs)if(sha(await readFile(path.resolve(ROOT,proof.path)))!==proof.sha256)throw Error('Plan source SHA changed');
const adapterProof={path:path.relative(ROOT,import.meta.filename),sha256:sha(await readFile(import.meta.filename)),draw_validator_sha256:sha(await readFile(path.join(ROOT,'scripts/decadal_client_proof_v2.mjs')))};
async function immutable(p,b){b=Buffer.from(b);try{if(!(await readFile(p)).equals(b))throw Error('Immutable conflict');return}catch(e){if(e.code!=='ENOENT')throw e}
 const t=p+'.'+process.pid+'.partial';await writeFile(t,b,{flag:'wx'});try{await link(t,p)}finally{await unlink(t)}}
await mkdir(path.join(OUT,'raw'),{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.CLIMATE_BROWSER_EXECUTABLE||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
try{
 const page=await browser.newPage();page.setDefaultTimeout(90000);
 await page.goto(URL,{waitUntil:'domcontentloaded'});
 await page.waitForFunction(()=>window.Shiny?.shinyapp?.$socket?.readyState===1);
 await page.evaluate(()=>{window.__personaGeneration={};window.__personaRender={};jQuery(document).on('shiny:value.personaAudit',e=>{if(e.name?.startsWith('table_')){window.__personaGeneration[e.name]=(window.__personaGeneration[e.name]||0)+1;window.__personaRender[e.name]={x_null:e.value?.x===null,server_value:e.value,generation:window.__personaGeneration[e.name]}}})});
 await page.locator('a[data-value="decad_data"]').evaluate(e=>e.click());
 await page.locator('#allreg_dc').click();
 await page.waitForFunction(()=>Object.keys(document.querySelector('#stn_dc')?.selectize?.options||{}).length>200);
 await page.waitForTimeout(2000);
 const national=await page.evaluate(()=>Object.fromEntries(['region_dc','stn_dc','syear_dc','smonth_dc'].map(k=>[k,document.getElementById(k).selectize.options])));
 await immutable(path.join(OUT,'national-source-controls.json'),JSON.stringify(national,null,2));
 for(const r of plan.requests)for(const name of r.inputs.stn_dc){
  const matches=Object.values(national.stn_dc).filter(o=>o.value===name||o.label===name);
  if(matches.length!==1)throw Error('National source selector ambiguous: '+name);
 }
 async function freshDraw(request,beforeGeneration){
  return page.evaluate(async({request,beforeGeneration})=>{
   const wrapper=document.getElementById('table_'+request.table);
   const s=Array.from(jQuery.fn.dataTable.settings).find(s=>wrapper?.contains(s.nTable));
   if(!s)throw Error('No live DataTable');
   const el=s.nTable,dt=jQuery(el).DataTable(),beforeDraw=s.iDraw;
   if(s.oFeatures.bServerSide===false&&!s.ajax){
    const rendered=window.__personaRender['table_'+request.table];
    await new Promise(resolve=>{jQuery(el).one('draw.dt',resolve);dt.page.len(-1).draw()});
    return {source_tab_label:document.querySelector('a[href="#'+wrapper.closest('.tab-pane')?.id+'"]')?.textContent,caption:wrapper.querySelector('caption')?.textContent,header_html:(el.querySelector('thead')||wrapper.querySelector('thead'))?.outerHTML,
     rows:dt.data().toArray(),native_shiny_data:rendered.server_value.x.data,info:dt.page.info(),source_inputs:Object.fromEntries(Object.keys(request.inputs).map(k=>[k,Shiny.shinyapp.$inputValues[k]])),
     transport:{mode:'CLIENT_SHINY_EMBEDDED',server_side:false,ajax:null,before_draw:beforeDraw,draw_after:s.iDraw,output_generation_before:beforeGeneration,output_generation_after:rendered.generation}};
   }
   const proof=await new Promise((resolve,reject)=>{
    let sent=null,response=null;const timer=setTimeout(()=>{jQuery(el).off('.personaFresh');reject(Error('Fresh draw deadline'))},60000);
    jQuery(el).on('preXhr.dt.personaFresh',(_e,settings,data)=>{if(settings===s)sent=structuredClone(data)});
    jQuery(el).on('xhr.dt.personaFresh',(_e,settings,json)=>{if(settings===s)response=json&&{draw:json.draw,recordsTotal:json.recordsTotal,recordsFiltered:json.recordsFiltered}});
    jQuery(el).on('draw.dt.personaFresh',()=>{if(sent&&response&&Number(sent.draw)===Number(response.draw)&&Number(sent.draw)>beforeDraw){clearTimeout(timer);jQuery(el).off('.personaFresh');resolve({request:sent,response,before_draw:beforeDraw})}});
    dt.page.len(-1).draw();
   });
   return {source_tab_label:document.querySelector('a[href="#'+wrapper.closest('.tab-pane')?.id+'"]')?.textContent,caption:wrapper.querySelector('caption')?.textContent,header_html:(el.querySelector('thead')||wrapper.querySelector('thead'))?.outerHTML,
    rows:dt.data().toArray(),info:dt.page.info(),source_inputs:Object.fromEntries(Object.keys(request.inputs).map(k=>[k,Shiny.shinyapp.$inputValues[k]])),
    transport:{...proof,output_generation_before:beforeGeneration,output_generation_after:window.__personaGeneration['table_'+request.table]||0},
    controls:[...document.querySelectorAll('#shiny-tab-'+request.tab+' select')].map(e=>({id:e.id,value:e.value,options:e.selectize?.options||[...e.options].map(x=>({value:x.value,label:x.textContent}))}))};
  },{request,beforeGeneration});
 }
 for(const request of plan.requests){
  const target=path.join(OUT,'raw',request.id+'.json'),proofPath=target+'.proof.json';
  try{const proof=JSON.parse(await readFile(proofPath));if(sha(await readFile(target))!==proof.sha256)throw Error('Cache SHA mismatch');console.log(JSON.stringify({cached:request.id}));continue}catch(e){if(e.code!=='ENOENT')throw e}
  try{
   let generation=await page.evaluate(k=>window.__personaGeneration['table_'+k]||0,request.table);
   await page.locator('a[data-value="'+request.tab+'"]').evaluate(e=>e.click());
   // Set regions first; dependent station options are server-generated.
   const regionInputs=Object.fromEntries(Object.entries(request.inputs).filter(([k])=>k.startsWith('region_')));
   if(Object.keys(regionInputs).length){await page.evaluate(inputs=>{for(const[k,v]of Object.entries(inputs)){const e=document.getElementById(k);if(e?.selectize)e.selectize.setValue(v);Shiny.setInputValue(k,v,{priority:'event'})}},regionInputs);await page.waitForTimeout(1500)}
   await page.waitForFunction(inputs=>Object.entries(inputs).every(([k,v])=>{const e=document.getElementById(k);return e&&(!e.selectize||(Array.isArray(v)?v:[v]).every(x=>Object.hasOwn(e.selectize.options,x)))}),request.inputs);
   await page.evaluate(table=>{const pane=document.getElementById('table_'+table)?.closest('.tab-pane');if(pane)document.querySelector('a[href="#'+pane.id+'"]')?.click()},request.table);
   await page.evaluate(()=>{document.getElementById('smonth_dc').selectize.setValue(['1']);Shiny.setInputValue('smonth_dc',['1'],{priority:'event'})});
   await page.waitForTimeout(1500);
   await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'));
   generation=await page.evaluate(k=>window.__personaGeneration['table_'+k]||0,request.table);
   const remainingInputs=Object.fromEntries(Object.entries(request.inputs).filter(([k])=>!k.startsWith('region_')));
   await page.evaluate(inputs=>{for(const[k,v]of Object.entries(inputs)){const e=document.getElementById(k);if(e?.selectize)e.selectize.setValue(v);Shiny.setInputValue(k,v,{priority:'event'})}},remainingInputs);
   await page.waitForFunction(({table,generation})=>(window.__personaGeneration['table_'+table]||0)>generation&&!document.documentElement.classList.contains('shiny-busy'),{table:request.table,generation});
   await page.waitForTimeout(1500);
   const unavailable=await page.evaluate(({request,generation})=>{
    const render=window.__personaRender['table_'+request.table];
    if(render?.x_null&&render.generation>generation)return{status:'SOURCE_RETURNED_NULL_WIDGET_NOT_ABSENCE_PROOF',
      source_inputs:Object.fromEntries(Object.keys(request.inputs).map(k=>[k,Shiny.shinyapp.$inputValues[k]])),
      source_render:render,output_generation_before:generation,table_html:document.getElementById('table_'+request.table)?.outerHTML};
    return null;
   },{request,generation});
   if(unavailable){
    for(const[k,v]of Object.entries(request.inputs))if(String(unavailable.source_inputs[k])!==String(v))throw Error('NULL-render input mismatch');
    const bytes=Buffer.from(JSON.stringify(unavailable,null,2));await immutable(target,bytes);
    await immutable(proofPath,JSON.stringify({source_url:URL,request,requested_inputs:unavailable.source_inputs,adapter_proof:adapterProof,plan_sha256:sha(planBytes),sha256:sha(bytes),bytes:bytes.length,rows:null,retrieved_at:new Date().toISOString(),fresh_draw_verified:false,fresh_shiny_render_verified:true,status:unavailable.status},null,2));
    console.log(JSON.stringify({source_null_widget:request.id}));continue;
   }
   await page.waitForFunction(table=>Array.from(jQuery.fn.dataTable.settings).some(s=>document.getElementById('table_'+table)?.contains(s.nTable)),request.table);
   await page.waitForTimeout(1500);
   const mode=await page.evaluate(t=>{const w=document.getElementById('table_'+t);const s=Array.from(jQuery.fn.dataTable.settings).find(s=>w?.contains(s.nTable));return{serverSide:s?.oFeatures.bServerSide,ajax:s?.ajax,render:window.__personaRender['table_'+t]}},request.table);
   await immutable(path.join(OUT,'raw',request.id+'.transport-mode.json'),JSON.stringify(mode,null,2));
   let first=await freshDraw(request,generation);validateDrawProof(first,request.inputs);
   await page.waitForTimeout(1500);
   const result=await freshDraw(request,generation);validateDrawProof(result,request.inputs);
   if(JSON.stringify(first.rows)!==JSON.stringify(result.rows))throw Error('Consecutive fresh responses differ; retry after source settles');
   result.freshness_pair={first_transport:first.transport,first_rows_sha256:sha(JSON.stringify(first.rows)),second_rows_sha256:sha(JSON.stringify(result.rows))};
   const bytes=Buffer.from(JSON.stringify(result,null,2));await immutable(target,bytes);
   await immutable(proofPath,JSON.stringify({source_url:URL,request,requested_inputs:result.source_inputs,adapter_proof:adapterProof,plan_sha256:sha(planBytes),sha256:sha(bytes),bytes:bytes.length,rows:result.rows.length,retrieved_at:new Date().toISOString(),fresh_draw_verified:true,source_table_identity:result.source_tab_label,transport_mode:result.transport.mode||'SERVER_SIDE_XHR',status:result.rows.length?'RAW_ACQUIRED_NOT_NORMALIZED':'FRESH_EMPTY_RESPONSE_NOT_ABSENCE_PROOF'},null,2));
   console.log(JSON.stringify({downloaded:request.id,rows:result.rows.length}));
  }catch(e){const debug=await page.evaluate(request=>({pane_text:document.getElementById('shiny-tab-'+request.tab)?.textContent,
    table_html:document.getElementById('table_'+request.table)?.outerHTML,
    source_inputs:Object.fromEntries(Object.keys(request.inputs).map(k=>[k,Shiny.shinyapp.$inputValues[k]])),
    tables:Array.from(jQuery.fn.dataTable.settings).map(s=>({id:s.nTable.id,connected:s.nTable.isConnected}))}),request).catch(()=>null);
   await appendFile(path.join(OUT,'failures.jsonl'),JSON.stringify({request_id:request.id,error_type:e.name,error_message:e.message,at:new Date().toISOString(),debug})+'\n');console.log(JSON.stringify({failed:request.id,error:e.message}))}
 }
}finally{await browser.close()}
