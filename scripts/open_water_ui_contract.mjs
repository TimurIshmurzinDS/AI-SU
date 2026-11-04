// Shared fail-closed checks for real-server acceptance; no network or writes.
import assert from 'node:assert/strict';

export const ENTITY_BY_SCOPE={BALKHASH_LAKE:'ent_574a2e7e7c6d589ea0162d407a844559',
  ILI_KAZAKHSTAN_RIVER:'ent_b4e4255bf6645527b05a0e2871dc4520',ILI_DELTA:'ent_b4e4255bf6645527b05a0e2871dc4520'};
export const EXPECTED_MONTHS=Array.from({length:37},(_,i)=>`${2023+Math.floor((9+i)/12)}-${String((9+i)%12+1).padStart(2,'0')}`);

export function validateBaseUrl(value){
  const url=new URL(value);
  assert(!url.username&&!url.password&&!url.search&&!url.hash&&url.pathname==='/','BASE_URL_MUST_BE_AN_ORIGIN');
  assert(url.protocol==='https:'||(url.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(url.hostname)),
    'HTTPS_REQUIRED_EXCEPT_LOOPBACK');
  return url.origin;
}

export function validateCredentialPrivacy(platform,mode){
  assert.equal(platform,'linux','LINUX_PRIVATE_CREDENTIAL_FILE_REQUIRED');
  assert.equal(mode&0o077,0,'CREDENTIAL_FILE_MUST_BE_PRIVATE_CHMOD_600');
}

export function isReadOnlyBrowserRequest(method){return method==='GET'||method==='HEAD';}

export function expectedMaskUrls(observations,base,jobId){
  return observations.flatMap(({row,palette})=>{
    assert(row?.mask_tiles?.length>0,'EVERY_SELECTED_OBSERVATION_REQUIRES_RASTER_MASKS');
    assert(['cyan','orange'].includes(palette),'MASK_PALETTE_INVALID');
    return row.mask_tiles.map(tile=>{
      const url=new URL(tile.url,base);
      assert.equal(url.origin,base,'MASK_ORIGIN_MISMATCH');
      const identity=url.pathname.match(/^\/api\/eo\/full-extent\/jobs\/([^/]+)\/months\/(\d{4}-\d{2})\/tiles\/[^/]+\.png$/);
      assert(identity&&identity[1]===jobId&&identity[2]===row.date.slice(0,7),'MASK_JOB_OR_MONTH_MISMATCH');
      assert(/^[a-f0-9]{64}$/.test(tile.sha256),'MASK_PROVENANCE_SHA_REQUIRED');
      const pins=url.searchParams.getAll('sha256');
      assert(pins.length<=1&&(!pins.length||pins[0]===tile.sha256),'MASK_REVISION_PIN_MISMATCH');
      url.searchParams.set('sha256',tile.sha256);
      url.searchParams.set('palette',palette);return url.href;
    });
  }).sort();
}

export function canonicalEvidence(value){
  const normalize=value=>Array.isArray(value)?value.map(normalize):value&&typeof value==='object'
    ?Object.fromEntries(Object.keys(value).sort().map(key=>[key,normalize(value[key])])):value;
  return JSON.stringify(normalize(value));
}

export function validateSavedReport(report,{now=Date.now(),maxAgeMinutes=120}={}){
  assert(Number.isInteger(report.id)&&report.id>0&&typeof report.title==='string'&&report.title.trim(),'PERSISTED_REPORT_REQUIRED');
  assert(Number.isFinite(maxAgeMinutes)&&maxAgeMinutes>0&&maxAgeMinutes<=1440,'REPORT_AGE_LIMIT_INVALID');
  assert(typeof report.generated_at==='string'&&/(Z|[+-]\d\d:\d\d)$/.test(report.generated_at),'REPORT_TIMEZONE_REQUIRED');
  const generated=Date.parse(report.generated_at);
  assert(Number.isFinite(generated)&&now-generated<=maxAgeMinutes*60000&&generated-now<=300000,'FRESH_REPORT_REQUIRED');
  const content=typeof report.content_json==='string'?JSON.parse(report.content_json):report.content_json;
  const attachments=(content?.attachments??[]).filter(row=>row?.kind==='surface_area_analysis');
  assert(attachments.length>=2,'SURFACE_AREA_ATTACHMENTS_REQUIRED');
  assert.deepEqual([...new Set(attachments.map(row=>row.entity_id))].sort(),[...new Set(Object.values(ENTITY_BY_SCOPE))].sort(),'EXACTLY_TWO_CANONICAL_ENTITIES_REQUIRED');
  const found=[];
  for(const attachment of attachments){
    assert.equal(attachment.start,'2023-10-21','EXACT_ARCHIVE_WINDOW_REQUIRED');
    assert.equal(attachment.end,'2026-10-21','EXACT_ARCHIVE_WINDOW_REQUIRED');
    assert(attachment.warnings?.includes('SCIENTIFIC_VALIDATION_INCOMPLETE'),'SCIENTIFIC_LIMITATION_MISSING');
    for(const series of attachment.series??[]){
      assert.equal(attachment.entity_id,ENTITY_BY_SCOPE[series.object_scope],'SCOPE_ENTITY_MISMATCH');
      assert.equal(series.scope,'FULL_REQUESTED_AOI','BOUNDED_SAMPLE_IS_NOT_FULL_ARCHIVE');
      assert.deepEqual(series.monthly?.map(row=>row.month),EXPECTED_MONTHS,'37_DISTINCT_ORDERED_MONTHS_REQUIRED');
      assert(series.observations?.length>0,'OBSERVATIONS_REQUIRED');
      assert(series.observations.every(row=>row.scientific_validation==='COMPUTED_UNVALIDATED'),'UNREVIEWED_VALIDATION_PROMOTION');
      for(const row of series.monthly){
        if(row.comparative_eligible===true){
          assert(row.full_calendar_month===true&&row.calendar_eligible!==false&&row.quality_state==='COMPLETE'
            &&typeof row.area_km2==='number'&&Number.isFinite(row.area_km2)&&row.area_km2>=0,'INVALID_COMPARATIVE_MONTH');
        }
      }
      assert.equal(series.monthly[0].full_calendar_month,false,'BOUNDARY_MONTH_MUST_REMAIN_PARTIAL');
      assert.equal(series.monthly.at(-1).full_calendar_month,false,'BOUNDARY_MONTH_MUST_REMAIN_PARTIAL');
      found.push({entityId:attachment.entity_id,label:attachment.label,series});
    }
  }
  assert.deepEqual(found.map(row=>row.series.object_scope).sort(),Object.keys(ENTITY_BY_SCOPE).sort(),'EXACTLY_THREE_SCOPES_REQUIRED');
  assert.equal(new Set(found.map(row=>row.series.series_id)).size,3,'THREE_SERIES_IDENTITIES_REQUIRED');
  return {series:found,attachments,monthlyOutcomes:111};
}

function parseCsv(text){
  text=text.replace(/^\uFEFF/,'');
  const records=[];let row=[],cell='',quoted=false,closed=false;
  const field=()=>{row.push(cell);cell='';closed=false;};
  const record=()=>{field();records.push(row);row=[];};
  for(let i=0;i<text.length;i++){
    const char=text[i];
    if(quoted){
      if(char==='"'&&text[i+1]==='"'){cell+='"';i++;}
      else if(char==='"'){quoted=false;closed=true;}
      else cell+=char;
    }else if(char===',')field();
    else if(char==='\n'||char==='\r'){if(char==='\r'&&text[i+1]==='\n')i++;record();}
    else if(char==='"'){assert(!cell&&!closed,'CSV_QUOTE_INVALID');quoted=true;}
    else {assert(!closed,'CSV_AFTER_QUOTE_INVALID');cell+=char;}
  }
  assert(!quoted,'CSV_UNTERMINATED_QUOTE');
  if(row.length||cell||closed)record();
  const header=records.shift();
  assert(header?.length&&header.every(Boolean)&&new Set(header).size===header.length,'CSV_HEADER_INVALID');
  return records.map(row=>{assert.equal(row.length,header.length,'CSV_ROW_WIDTH_INVALID');return Object.fromEntries(header.map((key,i)=>[key,row[i]]));});
}

export function validateSelectedCsv(text,{entityId,label,series,months}){
  const rows=parseCsv(text);
  assert.equal(rows.length,2,'EXACTLY_TWO_SELECTED_RECORDS_REQUIRED');
  assert.deepEqual(rows.map(row=>row.month).sort(),[...months].sort(),'SELECTED_MONTHS_MISMATCH');
  assert.equal(new Set(rows.map(row=>row.month)).size,2,'SELECTED_MONTHS_DUPLICATED');
  for(const row of rows){
    const source=series.monthly.find(item=>item.month===row.month);
    assert(typeof source?.area_km2==='number'&&Number.isFinite(source.area_km2),'CSV_AREA_MISSING');
    const expected={entity_id:entityId,label,series_id:series.series_id,object_scope:series.object_scope,
      scope:series.scope,aoi_spatial_id:series.aoi_spatial_id,aoi_checksum:series.aoi_checksum,
      method_version:series.method_version,parameters_hash:series.parameters_hash,month:source.month,
      area_km2:source.area_km2,area_lower_km2:source.area_lower_km2,area_upper_km2:source.area_upper_km2,
      quality_state:source.quality_state,sample_count:source.sample_count,product_ids:source.product_ids.join(';'),
      window_start:source.window_start,window_end:source.window_end,full_calendar_month:source.full_calendar_month,
      comparative_eligible:source.comparative_eligible,quality_flags:(source.quality_flags??[]).join(';'),
      unavailable_reason:source.unavailable_reason};
    for(const [key,value] of Object.entries(expected)){
      assert(Object.hasOwn(row,key),`CSV_REQUIRED_COLUMN_MISSING_${key}`);
      const raw=value==null?'':String(value),safe=/^[=+@\-\t\r]/.test(raw)?"'"+raw:raw;
      assert.equal(row[key],safe,`CSV_${key}_MISMATCH`);
    }
  }
  return rows;
}
