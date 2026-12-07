// Provider climate normals remain separate from dated daily observations.
import{chromium}from'../frontend/node_modules/@playwright/test/index.mjs';
import{readFile,writeFile,mkdir}from'node:fs/promises';
import{createHash}from'node:crypto';import path from'node:path';
const ROOT=path.resolve(import.meta.dirname,'..');
const OUT=path.join(ROOT,'output/basin-coverage/geoai-20261117/kazhydromet-climate');
const RAW=path.join(ROOT,'AI-For-Energy-parser/storage/evidence/kazhydromet_climate/normals');
await mkdir(RAW,{recursive:true});
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
const receipts=[];
try{
 const page=await browser.newPage();
 await page.goto('http://ecodata.kz:3838/app_persona/',{waitUntil:'domcontentloaded'});
 const docs=await page.evaluate(()=>Object.fromEntries(['predislovie_temp','predislovie_osadky','poyasneniya_tab','poyasneniya_tab_osadky'].map(k=>[k,document.querySelector('#shiny-tab-'+k).innerText||document.querySelector('#shiny-tab-'+k).textContent])));
 await writeFile(path.join(RAW,'methodology.json'),JSON.stringify(docs,null,2));
 for(const key of ['spr_temp_01','spr_precip_2_1']){
  await page.locator('a[data-value="tab_'+key+'"]').evaluate(e=>e.click());
  await page.waitForFunction(k=>window.jQuery?.fn?.DataTable&&document.querySelector('#table_'+k+' table'),key,{timeout:60000});
  for(const region of ['KZ-ABA','KZ-ALM','KZ-KAR','KZ-ZHA','KZ-ZHE']){
   await page.evaluate(({key,region})=>Shiny.setInputValue('region_'+key,region),{key,region});
   await page.waitForTimeout(1000);
   await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'),{timeout:60000});
   await page.evaluate(k=>jQuery(document.querySelector('#table_'+k+' table')).DataTable().page.len(-1).draw(),key);
   await page.waitForFunction(k=>{const d=jQuery(document.querySelector('#table_'+k+' table')).DataTable();return d.page.info().end===d.page.info().recordsDisplay},key,{timeout:60000});
   const result=await page.evaluate(k=>{const table=document.querySelector('#table_'+k+' table');const dt=jQuery(table).DataTable();return{caption:table.querySelector('caption')?.textContent,header_html:table.querySelector('thead')?.outerHTML,rows:dt.data().toArray(),info:dt.page.info(),region_input:Shiny.shinyapp.$inputValues['region_'+k]};},key);
   if(result.region_input!==region||result.rows.length!==result.info.recordsDisplay)throw new Error('Incomplete or wrong regional table');
   const target=path.join(RAW,key+'-'+region+'.json');const bytes=Buffer.from(JSON.stringify(result,null,2));await writeFile(target,bytes);
   receipts.push({table_id:key,region,rows:result.rows.length,source_url:'http://ecodata.kz:3838/app_persona/',retrieved_at:new Date().toISOString(),local_path:path.relative(ROOT,target).replaceAll('\\','/'),sha256:createHash('sha256').update(bytes).digest('hex')});
   console.log(JSON.stringify({table:key,region,rows:result.rows.length}));
  }
 }
 await writeFile(path.join(OUT,'normals-download-receipts.json'),JSON.stringify({downloads:receipts},null,2));
}finally{await browser.close();}
