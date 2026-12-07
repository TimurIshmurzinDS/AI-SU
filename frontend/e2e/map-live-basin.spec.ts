import { test, expect } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";

test("live full basin: normal login, 193 exact zones and canonical meteorological selection", async ({ page }) => {
  test.skip(process.env.LIVE_BASIN_VERIFICATION !== "1", "Requires explicitly enabled live local account fixture");
  test.setTimeout(process.env.LIVE_BASIN_ALL_ZONE_HITS === "1" ? 600_000 : 180_000);
  const email=`basin-verification-${randomUUID()}@example.com`;
  const password=`Verify-${randomUUID()}-aA1!`;
  const register=await page.request.post(`${process.env.LIVE_BASIN_REGISTER_ORIGIN ?? ""}/api/auth/register`,{data:{email,password,full_name:"Local basin verification fixture"}});
  expect(register.status()).toBe(201);
  expect((await register.json()).role).toBe("user");
  await page.goto("/login");
  await page.locator('input[type="email"]').fill(email);
  await page.locator('input[type="password"]').fill(password);
  await page.locator('button[type="submit"]').click();
  await expect(page).not.toHaveURL(/\/login/, {timeout:30_000});
  const me=await page.request.get("/api/auth/me");
  expect(me.status()).toBe(200);
  expect((await me.json()).role).toBe("user");
  const pages=[];
  for(const offset of [0,100]) {
    const r=await page.request.get(`/api/analytics/assessment/basin-reference?feature_type=subbasin_l7&limit=100&offset=${offset}`);
    expect(r.status()).toBe(200);pages.push(await r.json());
  }
  const zones=pages.flatMap(p=>p.features);
  expect(zones).toHaveLength(193);
  expect(new Set(zones.map(z=>z.properties.reference_feature_id)).size).toBe(193);
  const repairedPointerIds:string[]=[];
  let verifiedInventoryIds:string[]=[];
  let verifiedChineseInventoryIds:string[]=[];
  let inventoryCoverage:any=null;
  if(process.env.LIVE_BASIN_INTEGRATION === "1") {
    expect(pages.every(p=>p.status==="ok" && !p.storage_origin)).toBe(true);
    const proofBytes=await readFile(resolve("../data/assessment_context/ili-balkhash-l7-repaired-v1.proof.json"));
    const proof=JSON.parse(proofBytes.toString("utf8"));
    const derivativeBytes=await readFile(resolve("../data/assessment_context",proof.derivative_file));
    expect(createHash("sha256").update(derivativeBytes).digest("hex")).toBe(proof.derivative_sha256);
    const derivative=JSON.parse(derivativeBytes.toString("utf8"));
    for(const id of ["4070247130","4070273270"]) {
      const repaired=zones.find(z=>z.properties.source_feature_id===id);
      expect(repaired?.properties.geometry_revision?.status).toBe("APPLIED_DISPLAY_ONLY");
      expect(repaired?.properties.geometry_revision?.analytical_context_basis).toBe("ORIGINAL_SOURCE_GEOMETRY_UNCHANGED");
      expect(repaired.properties.geometry_revision.derivative_sha256).toBe(proof.derivative_sha256);
      expect(repaired.properties.geometry_revision.proof_sha256).toBe(createHash("sha256").update(proofBytes).digest("hex"));
      expect(repaired.geometry).toEqual(derivative.features.find((f:any)=>String(f.properties.HYBAS_ID)===id).geometry);
      expect(repaired.properties.boundary_sha256).toBe(proof.boundary_sha256);
      expect(repaired.properties.geoai_context.every((r:any)=>r.boundary_sha256===proof.boundary_sha256)).toBe(true);
    }
    const inventoryResponse=await page.request.get("/api/analytics/assessment/inventory?scope=ili-balkhash-full");
    expect(inventoryResponse.status()).toBe(200);
    const inventory=(await inventoryResponse.json()).data;
    expect(inventory.membership_storage_origin).toBe("DWH_REVIEWED_MEMBERSHIP");
    expect(inventory.scope_code).toBe("ili-balkhash-full");
    expect(["ok","partial"]).toContain(inventory.status);
    expect(inventory.coverage.unavailable_sections).toEqual([]);
    expect(inventory.coverage.truncated.every((section:string)=>section==="members_without_observations")).toBe(true);
    expect(inventory.gaps.some((g:any)=>g.code==="REVIEWED_MEMBER_MISSING_FROM_DWH")).toBe(false);
    inventoryCoverage={status:inventory.status,...inventory.coverage};
    expect(inventory.observational_coverage_complete).toBe(false);
    expect(inventory.counts.distinct_physical_plants).toBeNull();
    const scope=JSON.parse(await readFile(resolve("../output/basin-coverage/continuation-20261118/connected-membership/membership-payload.json"),"utf8"));
    const expectedIds=scope.members.filter((m:any)=>m.metadata.entity_type==="hydropower_plant").map((m:any)=>m.entity_id).sort();
    verifiedInventoryIds=inventory.entities.map((e:any)=>e.entity_id).sort();
    expect(verifiedInventoryIds).toEqual(expectedIds);
    expect(new Set(verifiedInventoryIds).size).toBe(verifiedInventoryIds.length);
    verifiedChineseInventoryIds=inventory.entities.filter((e:any)=>e.country_code==="CN").map((e:any)=>e.entity_id).sort();
    const expectedChineseIds=scope.members.filter((m:any)=>m.metadata.entity_type==="hydropower_plant" && (m.metadata.country_code==="CN" || m.metadata.country==="China")).map((m:any)=>m.entity_id).sort();
    expect(verifiedChineseInventoryIds).toEqual(expectedChineseIds);
    expect(verifiedChineseInventoryIds.length).toBeGreaterThan(1);
    expect(inventory.entities.some((e:any)=>e.entity_id==="ent_c742999dfaeb95b23646b3bebd014be9")).toBe(true);
  }
  expect(zones.every(z=>z.properties.geoai_context?.length>=20)).toBe(true);
  expect(zones.every(z=>!z.properties.geoai_context_projection?.truncated)).toBe(true);
  expect(zones.every(z=>z.properties.geoai_context.every((r:any)=>r.metadata?.display_on_map!==false))).toBe(true);
  expect(zones.every(z=>z.properties.geoai_context.every((r:any)=>!["overture_place_count","intersecting_building_footprints"].includes(r.metric)))).toBe(true);
  const contextRows=zones.reduce((total,z)=>total+z.properties.geoai_context.length,0);
  for(const z of zones) {
    const rows=z.properties.geoai_context;
    for(const metric of ["esri_valid_fraction","nasadem_valid_fraction","modis_et_mm_year","modis_interpolated_input_days_percent","modis_snow_observed_fraction_mean"])
      expect(rows.some((r:any)=>r.metric===metric)).toBe(true);
    expect(rows.filter((r:any)=>r.metric==="mndwi_mean")).toHaveLength(2);
    expect(rows.find((r:any)=>r.metric==="esri_valid_fraction").metadata.period_start).toBe("2023-01-01");
    expect(rows.find((r:any)=>r.metric==="modis_et_mm_year").metadata.period_start).toBe("2025-01-01");
    if(process.env.LIVE_BASIN_CONTINUATION === "1") {
      expect(rows.find((r:any)=>r.metric==="gdo_spi1_area_weighted_mean").metadata.period_start).toBe("2024-12-21");
      expect(rows.find((r:any)=>r.metric==="gfm_evaluable_fraction").metadata.period_end).toBe("2024-06-30");
      expect(rows.filter((r:any)=>r.metric==="mndwi_mean" && r.metadata?.supersedes_asset_id)).toHaveLength(1);
      const hasNativeSupplement=process.env.LIVE_BASIN_NATIVE_SUPPLEMENT === "1" && z.properties.source_feature_id==="4070212600";
      const hasNativeGfm=process.env.LIVE_BASIN_NATIVE_GFM === "1" && z.properties.source_feature_id==="4070212390";
      expect(rows).toHaveLength(hasNativeSupplement||hasNativeGfm?50:48);
      if(hasNativeGfm) {
        const sample=rows.find((r:any)=>r.metric==="gfm_native_sample_flood_fraction");
        const area=rows.find((r:any)=>r.metric==="gfm_native_valid_area_fraction");
        expect(sample.value_numeric).toBe(0);
        expect(sample.metadata.period_start).toBe("2024-06-18");
        expect(area.value_numeric).toBeGreaterThan(0);
        expect(area.value_numeric).toBeLessThan(0.001);
        expect(rows.find((r:any)=>r.metric==="gfm_flood_fraction_of_evaluable").value_numeric).toBeNull();
      }
      if(hasNativeSupplement) {
        const native=rows.find((r:any)=>r.metric==="native_valid_sample_mndwi");
        const coverage=rows.find((r:any)=>r.metric==="native_valid_area_fraction");
        expect(native.metadata.period_start).toBe("2024-09-03");
        expect(Number.isFinite(native.value_numeric)).toBe(true);
        expect(coverage.value_numeric).toBeGreaterThan(0);
        expect(coverage.value_numeric).toBeLessThan(0.001);
        expect(rows.filter((r:any)=>r.metric==="mndwi_mean").every((r:any)=>r.value_numeric===null)).toBe(true);
      }
    }
  }
  const mapResponse=await page.request.get("/api/analytics/map/features?limit=10000",{timeout:60_000});
  expect(mapResponse.status()).toBe(200);
  const mapped=(await mapResponse.json()).data;
  const meteo=mapped.features.filter((f:any)=>f.type==="meteorological_station");
  expect(meteo).toHaveLength(38);
  const sample=meteo[0];
  await page.setViewportSize({width:1440,height:1000});
  await page.goto("/map");
  await expect(page.locator(".ai-su-catchment")).toHaveCount(193,{timeout:60_000});
  const eastern=zones.find(z=>JSON.stringify(z.geometry.coordinates).match(/84\.\d+/));
  expect(eastern).toBeTruthy();
  const zone=page.locator(`.ai-su-catchment[aria-label="${eastern.properties.reference_feature_id}"]`);
  await zone.focus();await zone.press("Enter");
  await expect(page.getByTestId("catchment-inspector")).toContainText(eastern.properties.reference_feature_id);
  await expect(page.getByTestId("catchment-inspector")).toContainText("Контекст GeoAI");
  await expect(page.getByTestId("catchment-inspector")).not.toContainText("Контуры зданий");
  await expect(page.getByTestId("catchment-inspector")).toContainText("2023 год");
  await expect(page.getByTestId("catchment-inspector")).toContainText("2025 год");
  const hit=await zone.evaluate(path=>{
    const box=path.getBoundingClientRect();
    for(let y=Math.max(0,box.top)+4;y<Math.min(innerHeight,box.bottom);y+=8)
      for(let x=Math.max(0,box.left)+4;x<Math.min(innerWidth,box.right);x+=8)
        if(document.elementFromPoint(x,y)===path)return {x,y};
    return null;
  });
  expect(hit).not.toBeNull();
  await page.mouse.click(hit!.x,hit!.y);
  await expect(page.getByTestId("catchment-inspector")).toContainText(eastern.properties.reference_feature_id);
  if(process.env.LIVE_BASIN_INTEGRATION === "1") {
    for(const id of ["4070247130","4070273270"]) {
      const repairedPath=page.locator(`.ai-su-catchment[aria-label="HydroBASINS:${id}"]`);
      // Normal keyboard selection pans to this zone; the prior eastern selection zoomed away.
      await repairedPath.focus();await repairedPath.press("Enter");
      await expect(page.getByTestId("catchment-inspector")).toContainText(`HydroBASINS:${id}`);
      const point=await repairedPath.evaluate(path=>{
        const box=path.getBoundingClientRect();
        for(let y=Math.max(0,box.top)+2;y<Math.min(innerHeight,box.bottom);y+=3)
          for(let x=Math.max(0,box.left)+2;x<Math.min(innerWidth,box.right);x+=3)
            if(document.elementFromPoint(x,y)===path)return {x,y};
        return null;
      });
      expect(point,`Repaired zone ${id} must have an actual visible pointer hit`).not.toBeNull();
      await page.mouse.click(point!.x,point!.y);
      await expect(page.getByTestId("catchment-inspector")).toContainText(`HydroBASINS:${id}`);
      repairedPointerIds.push(id);
    }
    await zone.focus();await zone.press("Enter");
  }
  const folder=resolve(process.env.LIVE_BASIN_OUTPUT ?? "../output/basin-coverage/geoai-20261117/live-map-verification");
  await mkdir(folder,{recursive:true});
  if(process.env.LIVE_BASIN_ALL_ZONE_HITS === "1") {
    const hits:string[]=[];
    for(const candidate of zones) {
      const id=candidate.properties.reference_feature_id;
      const path=page.locator(`.ai-su-catchment[aria-label="${id}"]`);
      await path.focus();await path.press("Enter");
      await expect(page.getByTestId("catchment-inspector")).toContainText(id);
      let point:{x:number,y:number}|null=null;
      await expect.poll(async()=> {
        point=await path.evaluate(element=> {
          const box=element.getBoundingClientRect();
          for(const step of [10,3])
            for(let y=Math.max(0,box.top)+1;y<Math.min(innerHeight,box.bottom);y+=step)
              for(let x=Math.max(0,box.left)+1;x<Math.min(innerWidth,box.right);x+=step)
                if(document.elementFromPoint(x,y)===element)return {x,y};
          return null;
        });
        return point!==null;
      },{timeout:10_000,message:`Visible pointer target for ${id}`}).toBe(true);
      await page.mouse.click(point!.x,point!.y);
      await expect(page.getByTestId("catchment-inspector")).toContainText(id);
      hits.push(id);
      await writeFile(resolve(folder,"all-zone-pointer-hits.json"),JSON.stringify({status:hits.length===193?"VERIFIED":"RUNNING",expected:193,verified_ids:hits,api_mocking:false},null,2));
    }
    expect(new Set(hits).size).toBe(193);
    await zone.focus();await zone.press("Enter");
  }
  await expect(page.getByText("Загрузка объектов...",{exact:true})).toBeHidden({timeout:60_000});
  await page.locator(".energy-map-search input").fill(sample.label);
  await expect(page.locator(".energy-map-search-results button",{hasText:sample.label}).first()).toBeVisible({timeout:60_000});
  await page.locator(".energy-map-search input").fill("");
  await page.screenshot({path:resolve(folder,"live-chinese-headwater-zone.png")});
  await page.getByTestId("catchment-inspector").getByText(/2025/).first().scrollIntoViewIfNeeded();
  await page.screenshot({path:resolve(folder,"live-water-energy-context.png")});
  await page.locator(".energy-map-search input").fill(sample.label);
  const result=page.locator(".energy-map-search-results button",{hasText:sample.label});
  await expect(result.first()).toContainText("Метеостанция");
  const observed=page.waitForResponse(r=>r.url().includes(`/hydro/entities/${sample.canonical_entity_id}/observations`)&&r.status()===200,{timeout:60_000});
  await result.first().click();
  const observations=(await (await observed).json()).data;
  expect(observations.status).toBe("OK");
  expect(observations.observations.length).toBeGreaterThan(0);
  expect(observations.observations.every((r:any)=>r.station_entity_id===sample.canonical_entity_id)).toBe(true);
  expect(observations.observations.some((r:any)=>r.source_provenance?.length)).toBe(true);
  await expect(page.locator(".observation-list")).toBeVisible();
  await page.screenshot({path:resolve(folder,"live-meteorology-canonical-selection.png")});
  const hpp=mapped.features.find((f:any)=>f.canonical_entity_id==="ent_5aeca723ccda530c987931dc336464fd");
  expect(hpp?.category).toBe("hpp");
  await page.locator(".energy-map-search input").fill(hpp.label);
  const hppProfile=page.waitForResponse(r=>r.url().includes(`/hydro/entities/${hpp.canonical_entity_id}/profile`)&&r.status()===200,{timeout:60_000});
  await page.locator(".energy-map-search-results button",{hasText:hpp.label}).first().click();
  const profile=(await (await hppProfile).json()).data;
  expect(profile.entity_id).toBe(hpp.canonical_entity_id);
  await page.screenshot({path:resolve(folder,"live-kapshagay-hpp-selection.png")});
  if(process.env.LIVE_BASIN_CONTINUATION === "1" || process.env.LIVE_BASIN_INTEGRATION === "1") {
    const chinese=mapped.features.find((f:any)=>f.canonical_entity_id==="ent_c742999dfaeb95b23646b3bebd014be9");
    expect(chinese?.geometry_role).toBe("PHYSICAL_GEOMETRY");
    await page.locator(".energy-map-search input").fill(chinese.label);
    const response=page.waitForResponse(r=>r.url().includes(`/hydro/entities/${chinese.canonical_entity_id}/profile`)&&r.status()===200,{timeout:60_000});
    await page.locator(".energy-map-search-results button",{hasText:chinese.label}).first().click();
    expect((await (await response).json()).data.entity_id).toBe(chinese.canonical_entity_id);
    await page.screenshot({path:resolve(folder,"live-chinese-hpp-selection.png")});
  }
  if(process.env.LIVE_BASIN_INTEGRATION === "1") {
    await writeFile(resolve(folder,"integration-receipt.json"),JSON.stringify({
      verified_at:new Date().toISOString(),api_mocking:false,
      rendered_zone_count:193,exact_geometry_and_proof_verified_ids:repairedPointerIds,
      pointer_tested_zone_ids:[eastern.properties.source_feature_id,...repairedPointerIds],
      pointer_coverage_semantics:"Three selected polygons tested; not an exhaustive 193-polygon click audit.",
      dwh_full_scope_hpp_ids:verifiedInventoryIds,dwh_chinese_hpp_ids:verifiedChineseInventoryIds,
      inventory_coverage:inventoryCoverage,
      canonical_inventory_is_not_physical_plant_census:true,
      chinese_hpp_profile_selected:"ent_c742999dfaeb95b23646b3bebd014be9",
      context_geometry_basis_preserved:true,external_basemap_completeness_asserted:false,
    },null,2));
  }
  await writeFile(resolve(folder,"receipt.json"),JSON.stringify({verified_at:new Date().toISOString(),authentication:"NORMAL_REGISTER_USER_ROLE_AND_BROWSER_LOGIN",api_mocking:false,zone_count:193,context_rows:contextRows,minimum_context_rows_per_zone:Math.min(...zones.map(z=>z.properties.geoai_context.length)),maximum_context_rows_per_zone:Math.max(...zones.map(z=>z.properties.geoai_context.length)),context_truncated:false,meteorological_station_count:38,selected_eastern_zone:eastern.properties.reference_feature_id,geometry_pointer_hit_verified:true,selected_entity:sample.canonical_entity_id,canonical_observation_count:observations.observations.length,exact_entity_match:true,source_provenance:true,kapshagay_hpp_entity:hpp.canonical_entity_id,hpp_profile_http_status:200},null,2));
});
