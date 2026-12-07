// Read-only inventory of official public climate applications; no table export mutation.
import {chromium} from '../frontend/node_modules/@playwright/test/index.mjs';
import {mkdir,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
const root=path.resolve(import.meta.dirname,'..');
const out=path.join(root,'output/ecodata-kazhydromet-closure-20261118/climate/inventory');
await mkdir(out,{recursive:true});
const browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless:true});
const proofs=[];
try{
 for(const app of ['app_persona','dm_climat_ru']){
  const page=await browser.newPage();const url=`http://ecodata.kz:3838/${app}/`;
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:60000});
  await page.waitForFunction(()=>window.Shiny?.shinyapp?.$socket?.readyState===1,{timeout:60000});
  await page.waitForTimeout(1500);
  const state=await page.evaluate(()=>({title:document.title,body:document.body.innerText,
   tabs:[...document.querySelectorAll('a[data-value]')].map(e=>({id:e.dataset.value,label:e.textContent.trim()})),
   controls:[...document.querySelectorAll('select,input')].map(e=>({id:e.id,name:e.name,type:e.type,value:e.value,min:e.min,max:e.max,
    options:e.selectize?e.selectize.options:e.options?[...e.options].map(o=>({value:o.value,label:o.textContent})):undefined})),
   links:[...document.querySelectorAll('a[href]')].map(e=>({href:e.getAttribute('href'),label:e.textContent.trim()}))}));
  for(const [name,bytes] of [[`${app}.json`,Buffer.from(JSON.stringify({url,retrieved_at:new Date().toISOString(),...state},null,2))],[`${app}.html`,Buffer.from(await page.content())]]){
   const target=path.join(out,name);await writeFile(target,bytes,{flag:'wx'});proofs.push({path:path.relative(root,target).replaceAll('\\','/'),sha256:createHash('sha256').update(bytes).digest('hex'),source_url:url});
  }
  console.log(JSON.stringify({app,tabs:state.tabs.length,controls:state.controls.length}));await page.close();
 }
 await writeFile(path.join(out,'proofs.json'),JSON.stringify(proofs,null,2),{flag:'wx'});
}finally{await browser.close();}
