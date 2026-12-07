// Native provider decadal aggregates, kept separate from daily and subdaily observations.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {readFile,writeFile,mkdir} from 'node:fs/promises';import {createHash} from 'node:crypto';
const base='output/ecodata-kazhydromet-closure-20261118/climate',out=base+'/decadal';
await mkdir(out,{recursive:true});
const plan=JSON.parse(await readFile(base+'/subdaily-all42/request-plan.json'));
const codes=plan.stations.map(x=>x.station_id).sort(),sha=b=>createHash('sha256').update(b).digest('hex');
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
try{
 const p=await browser.newPage();await p.goto('http://ecodata.kz:3838/dm_climat_ru/',{waitUntil:'domcontentloaded',timeout:60000});
 await p.locator('a[data-value="decad_data"]').evaluate(e=>e.click());await p.locator('#allreg_dc').click();
 await p.waitForFunction(()=>Object.keys(document.querySelector('#stn_dc')?.selectize?.options||{}).length>200);
 const regions=['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE'];
 await p.evaluate(regions=>document.getElementById('region_dc').selectize.setValue(regions),regions);
 await p.waitForTimeout(2000);await p.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:60000});
 const controls=await p.evaluate(()=>Object.fromEntries(['stn_dc','syear_dc','smonth_dc'].map(k=>[k,document.getElementById(k).selectize.options])));
 const missing=codes.filter(c=>!Object.hasOwn(controls.stn_dc,c));
 try{await readFile(out+'/regional-source-controls.json');}catch(e){if(e.code!=='ENOENT')throw e;await writeFile(out+'/regional-source-controls.json',JSON.stringify({controls,regions,canonical_station_codes:codes,station_identity_status:'Source uses names, not codes; raw regional archive requires later exact identity reconciliation'},null,2),{flag:'wx'});}
 const available=Object.keys(controls.stn_dc);
 if(!available.length)throw Error('No source station names exposed');
 const inputs={region_dc:regions,stn_dc:available,syear_dc:Object.keys(controls.syear_dc),smonth_dc:Object.keys(controls.smonth_dc)};
 await p.evaluate(inputs=>{for(const[k,v]of Object.entries(inputs))document.getElementById(k).selectize.setValue(v);},inputs);
 await p.waitForTimeout(2500);await p.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:180000});
 for(const table of ['table_dd_2','table_dd_3','table_dd_4']){
  const file=out+'/'+table+'.json',proof=file+'.proof.json';
  try{const old=JSON.parse(await readFile(proof));if(sha(await readFile(file))!==old.sha256)throw Error('Cache mismatch');continue;}catch(e){if(e.code!=='ENOENT')throw e;}
  await p.evaluate(table=>{const pane=document.getElementById(table).closest('.tab-pane'),a=document.querySelector('a[href="#'+pane.id+'"]');a?.click();},table);
  await p.waitForFunction(t=>document.querySelector('#'+t+' table'),table,{timeout:60000});
  await p.evaluate(t=>new Promise((resolve,reject)=>{const e=jQuery(document.querySelector('#'+t+' table'));const timer=setTimeout(()=>reject(Error('Draw timeout')),120000);e.one('draw.dt',()=>{clearTimeout(timer);resolve();});e.DataTable().page.len(-1).draw();}),table);
  const result=await p.evaluate(({table,inputs})=>{const e=document.querySelector('#'+table+' table'),d=jQuery(e).DataTable();return{table,header_html:e.querySelector('thead').outerHTML,rows:d.data().toArray(),info:d.page.info(),inputs:Object.fromEntries(Object.keys(inputs).map(k=>[k,Shiny.shinyapp.$inputValues[k]]))};},{table,inputs});
  for(const[k,v]of Object.entries(inputs))if(JSON.stringify([...v].sort())!==JSON.stringify([...result.inputs[k]].sort()))throw Error('Source identity mismatch');
  if(result.rows.length!==result.info.recordsDisplay)throw Error('Incomplete rows');
  const bytes=Buffer.from(JSON.stringify(result,null,2));await writeFile(file,bytes,{flag:'wx'});
  await writeFile(proof,JSON.stringify({source_url:'http://ecodata.kz:3838/dm_climat_ru/',table,sha256:sha(bytes),bytes:bytes.length,rows:result.rows.length,requested_inputs:inputs,retrieved_at:new Date().toISOString(),status:result.rows.length?'RAW_ACQUIRED_NOT_NORMALIZED':'EMPTY_RESPONSE_NOT_ABSENCE_PROOF'},null,2),{flag:'wx'});
  console.log(JSON.stringify({table,rows:result.rows.length,bytes:bytes.length}));
 }
}finally{await browser.close();}
