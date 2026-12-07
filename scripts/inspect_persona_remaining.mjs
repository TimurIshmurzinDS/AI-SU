import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {writeFile} from 'node:fs/promises';
const browser=await chromium.launch({executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
try{
 const page=await browser.newPage();await page.goto('http://ecodata.kz:3838/app_persona/',{waitUntil:'domcontentloaded',timeout:60000});
 await page.waitForFunction(()=>window.Shiny?.shinyapp?.$socket?.readyState===1);
 const results=[];
 for(const table of ['spr_temp_17','spr_precip_2_2','spr_precip_2_5','spr_precip_2_7']){
  await page.locator('a[data-value="tab_'+table+'"]').evaluate(e=>e.click());
  await page.waitForTimeout(2500);
  results.push(await page.evaluate(k=>({table:k,html:document.querySelector('#table_'+k)?.outerHTML,tab:document.querySelector('#shiny-tab-tab_'+k)?.textContent,
   tables:[...document.querySelectorAll('#table_'+k+' table')].map(t=>({id:t.id,classes:t.className,registered:jQuery.fn.dataTable.isDataTable(t),text:t.textContent.slice(0,1500)}))}),table));
 }
 await writeFile('output/ecodata-kazhydromet-closure-20261118/climate/persona-remaining-dom.json',JSON.stringify(results,null,2));
 console.log(JSON.stringify(results.map(r=>({table:r.table,tables:r.tables})),null,2));
}finally{await browser.close();}
