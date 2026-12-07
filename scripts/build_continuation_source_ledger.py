"""Read-only reconciliation of source execution; writes only continuation source audit outputs."""
from pathlib import Path
import json,hashlib
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'output/basin-coverage/continuation-20261118'
def read(p):return json.loads(p.read_text(encoding='utf8'))
def digest(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def proof(p):return {'path':p.relative_to(ROOT).as_posix(),'sha256':digest(p)}
def main():
 previous=ROOT/'output/basin-coverage/geoai-20261117/water-energy/source-execution.json';old=read(previous);sources=old['sources'];assert len(sources)==30
 for row in sources:
  row['status_basis']='Prior17November verified acquisition; final18November HLS is separately overridden below'
  row['manifest_proofs']=[proof(ROOT/p)for p in row.get('manifests',[])]
  if row['id']=='cems':row.update(execution_status='ACQUIRED_DEFINED_GFM_GDO_PRODUCTS_GLOFAS_ACCESS_REQUIRED',reason='GFM June2024 and GDO SPI1 calendar2024 acquired and context-ingested; GloFAS historical model-discharge not acquired anonymously.',status_basis='Current continuation manifests and exact DWH readback receipts',child_source_ids=['gfm','gdo','glofas'])
 hp=BASE/'hls-gapfill';hm=read(hp/'manifest.json');hi=read(hp/'dwh-context-ingestion.json');hr=read(hp/'dwh-readback-verification.json');hv=read(hp/'independent-verification.json');hpay=read(hp/'dwh-context-payload.json')
 assert digest(hp/'manifest.json')==hv['manifest_sha256']=='6165fc965746726df40314f5e89c7cff967c7e34c4d13beb16403bf19221f1d8'
 assert digest(hp/'dwh-context-payload.json')==hi['payload_sha256']==hr['source_payload_sha256']
 assert all(a['metadata']['source_manifest_sha256']==hv['manifest_sha256']for a in hpay['assets'])
 assert hi['records']==hr['context_rows_exactly_compared']==386 and hr['scope_context_rows_total']==244531
 hrow=next(r for r in sources if r['id']=='hls')
 hrow.update(execution_status='FINAL_GAPFILLED_AND_DWH_CONTEXT_VERIFIED',status_basis='Final18November manifest, exact readback and independent raster verification',reason='Bounded June-September2024 mixed-date spectral gapfill; no whole-history or contemporaneous-water-area claim.',additional_scenes=hm['additional_scene_count'],total_selected_scenes=len(hm['scene_ledger']),valid_fraction=hm['final_valid_fraction'],remaining_zero_zones=hm['remaining_zero_zones'],new_context_rows=hi['records'],new_assets=hi['assets'],proofs=[proof(hp/n)for n in ['manifest.json','dwh-context-ingestion.json','dwh-readback-verification.json','independent-verification.json']])
 extra=[];integrity=[{'source':'hls','final_manifest_matches_payload_and_independent_verification':True,'payload_matches_ingestion_and_readback':True}]
 for sid,folder in [('gfm','gfm-june2024'),('gdo','gdo-spi1-2024')]:
  p=BASE/'water-sources'/folder;m=read(p/'manifest.json');payload=read(p/'dwh-context-payload.json');receipt=read(p/'dwh-context-ingestion.json');rb=read(p/'dwh-readback-verification.json');ms=digest(p/'manifest.json');assert all(a['metadata']['source_manifest_sha256']==ms for a in payload['assets']);assert digest(p/'dwh-context-payload.json')==receipt['payload_sha256']==rb['source_payload_sha256'];assert receipt['records']==rb['context_rows_exactly_compared'];assert receipt['fact_observation_count_before']==receipt['fact_observation_count_after']==8283390
  for a in m['artifacts']:assert digest(ROOT/a['path'])==a['sha256']
  check={'source':sid,'manifest_matches_payload':True,'payload_matches_ingestion_and_readback':True,'derived_artifacts_verified':len(m['artifacts'])}
  if sid=='gfm':assert read(p/'source-ledger.json')==m['sources'];check.update(source_ledger_rows_equal_manifest=True,source_ledger_sha256=digest(p/'source-ledger.json'))
  integrity.append(check)
  row={'id':sid,'parent_source_id':'cems','execution_status':'ACQUIRED_AND_DWH_CONTEXT_VERIFIED','period_start':m['period_start'],'period_end':m['period_end'],'source_url':m['source_url'],'boundary_sha256':m['boundary_sha256'],'records':receipt['records'],'assets':receipt['assets'],'fact_observation_count_unchanged':8283390,'sources_count':len(m['sources']),'source_bytes':sum(s.get('bytes',0)for s in m['sources']),'proofs':[proof(p/n)for n in ['manifest.json','dwh-context-ingestion.json','dwh-readback-verification.json']],'limitations':m['limitations']}
  if sid=='gfm':row.update(catalog_items=m['catalog_items'],acquisitions=m['acquisitions'],coverage=read(p/'independent-verification.json'),measurement='Categorical SAR flood context sampled300m EPSG6933; quality-evaluable denominator; no flow/volume')
  else:row.update(native_resolution_degrees=.25,units=m['units'],baseline_period=m['baseline_period'],license=m['license'],source_periods=36,measurement='Native-grid intersection-area weighted meteorological drought SPI1; not basin discharge')
  extra.append(row)
 p=BASE/'china-hydropower';m=read(p/'manifest.json');i=read(p/'integration.json');e=read(p/'energy-facility-ingestion.json');o=read(p/'ontology-ingestion.json');correction=read(p/'alternative-coordinate-correction.json')
 extra.append({'id':'china_gem','execution_status':'EXISTING_MANUAL_SNAPSHOT_INTEGRATED_NOT_NEW_DOWNLOAD','official_reference_url':m['provider_reference_url'],'download_url':m['source_url'],'source_origin':m['source_origin'],'new_entities':i['inserted_entities'],'new_facilities':e['inserted_facilities'],'new_aliases':i['inserted_aliases'],'ontology_triples':o['triple_count'],'new_physical_points_after_correction':i['physical_points_published']-len(correction),'alternative_coordinates_demoted':len(correction),'approximate_coordinates_not_promoted':e['approximate_coordinates_not_promoted'],'proofs':[proof(p/n)for n in ['manifest.json','integration.json','energy-facility-ingestion.json','ontology-ingestion.json','alternative-coordinate-correction.json','snapshot-origin-manifest.json']],'limitations':['11 identity records do not mean11 newly verified physical points.','Provider source URL remains null; reference homepage does not establish original snapshot download provenance.','This is not a complete Chinese hydropower census.']})
 endpoints=read(BASE/'water-sources/endpoint-evidence.json')['requests'];downloads=read(BASE/'water-sources/download-evidence.json');idx={r['name']:r for r in endpoints+downloads}
 extra.extend([
 {'id':'glofas','parent_source_id':'cems','execution_status':'AUTHENTICATED_EWDS_RETRIEVAL_REQUIRED_NOT_ACQUIRED','proof':idx['glofas-catalog'],'api_access_evidence':read(BASE/'water-sources/glofas-api-access-evidence.json'),'reason':'Public catalogue is not a discharge archive; no authenticated EWDS request submitted. Modelled discharge must remain distinct from gauged observations.'},
 {'id':'dahiti_balkhash','execution_status':'LOGIN_REQUIRED_NOT_ACQUIRED','target_id':91,'proof':idx['dahiti-balkhash'],'reason':'Official Balkhash target explicitly requires login or registration to download water-level series; no credentials/account used. Datum/period of actual series not asserted.'},
 {'id':'grealm_balkhash','execution_status':'PROVIDER_UNAVAILABLE_NOT_ACQUIRED','proofs':[idx['grealm'],idx['grealm-retirement']],'reason':'G-REALM endpoint returned503; official USDA retirement page says IPAD no longer publicly available. No altimetry series or datum asserted.'}])
 result={'date':'2026-11-18','verified_at':datetime.now(timezone.utc).isoformat(),'scope':'Reviewed complete transboundary Ili-Balkhash basin; water-energy only','previous_ledger':proof(previous),'original_source_count':30,'sources':sources,'additional_source_executions':extra,'integrity_audit':integrity,'all_30_sources_downloaded':False,'all_history_downloaded':False,'source_family_and_child_rows_are_not_additive':True,'active_hls_gapfill_status':'FINAL_VERIFIED','scope_context_rows_total':hr['scope_context_rows_total'],'fact_observation_count_unchanged':hr['fact_observation_count'],'dwh_mutated_by_this_audit':False,'old_receipts_modified_by_this_audit':False}
 (BASE/'source-execution.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf8');print(json.dumps({'original_sources':30,'additional_rows':len(extra),'integrity':'PASS','output':str(BASE/'source-execution.json')}))
if __name__=='__main__':main()
