import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {writeFile} from 'node:fs/promises';
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
try{
 const page=await browser.newPage();await page.goto('http://ecodata.kz:3838/app_persona/',{waitUntil:'domcontentloaded',timeout:60000});
 await page.waitForFunction(()=>window.Shiny?.shinyapp?.$socket?.readyState===1);
 const results=[];
 for(const table of ['19','spr_temp_16','spr_temp_22','spr_temp_27','spr_precip_2_5','spr_precip_2_7']){
  await page.locator('a[data-value="tab_'+table+'"]').evaluate(e=>e.click());
  for(const region of ['KZ-ALM','KZ-ZHE']){
   await page.evaluate(({table,region})=>{const e=document.getElementById('region_'+table);if(e?.selectize)e.selectize.setValue(region);},{table,region});
   await page.waitForTimeout(2000);await page.waitForFunction(()=>!document.documentElement.classList.contains('shiny-busy'));
   results.push(await page.evaluate(({table,region})=>{
    const wrapper=document.getElementById('shiny-tab-tab_'+table);
    const settings=Array.from(jQuery.fn.dataTable.settings).find(s=>document.getElementById('table_'+table)?.contains(s.nTable));
    return {table,requested_region:region,text:wrapper?.textContent,controls:[...(wrapper?.querySelectorAll('select,input')||[])].map(e=>({id:e.id,value:e.value,source_value:Shiny.shinyapp.$inputValues[e.id],options:e.selectize?.options||[...(e.options||[])].map(o=>({value:o.value,text:o.textContent}))})),
     table_info:settings?jQuery(settings.nTable).DataTable().page.info():null};
   },{table,region}));
  }
 }
 await writeFile('output/ecodata-kazhydromet-closure-20261118/climate/persona-dynamic-controls-20261119.json',JSON.stringify({source_url:'http://ecodata.kz:3838/app_persona/',retrieved_at:new Date().toISOString(),results},null,2),{flag:'wx'});
 console.log(JSON.stringify(results.map(r=>({table:r.table,region:r.requested_region,controls:r.controls.map(c=>({id:c.id,options:Object.keys(c.options).length,value:c.source_value})),table_info:r.table_info})),null,2));
}finally{await browser.close();}
