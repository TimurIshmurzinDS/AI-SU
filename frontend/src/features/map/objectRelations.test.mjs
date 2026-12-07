import assert from 'node:assert/strict';
import test from 'node:test';
import { presentObjectRelations, objectRelationQuery } from './objectRelations.ts';

test('documentary water links and shared-river stations retain distinct meaning and evidence', () => {
  const result = presentObjectRelations({relations: [
    {id:'a', relation_type:'LOCATED_ON_RIVER', target_label:'Чарын', provenance:{source_url:'https://example.org/document'}},
    {id:'b', relation_type:'SHARED_SOURCE_BACKED_CANONICAL_RIVER', target_label:'Сарытогай', via_label:'Чарын', provenance:{source_url:'https://example.org/station'}},
    {id:'c', relation_type:'DOWNSTREAM_PATH', target_label:'Приток выше по течению', provenance:{source_url:'https://example.org/routing'}},
    {id:'d', relation_type:'USES_WATER_FROM', target_label:'Бестюбе', provenance:{source_url:'javascript:alert(1)'}},
  ]});
  assert.equal(result.relations.length, 2);
  assert.match(result.relations[0].label, /Расположен на реке/);
  assert.match(result.relations[1].label, /общей реке/);
  assert.equal(result.relations[1].sourceUrl, 'https://example.org/station');
  assert.equal(result.relations[1].via, 'Чарын');
});
test('spatial intersections and distance are separate from confirmed flow; unnamed and invalid distances excluded', () => {
  const result = presentObjectRelations({spatial_neighbors:[
    {id:'a',label:'Алаколь',relation_type:'SPATIAL_INTERSECTION',distance_m:0},
    {id:'b',label:'Гидропост',relation_type:'SPATIAL_NEARBY',distance_m:450.4},
    {id:'c',label:'Название в источниках не установлено',relation_type:'SPATIAL_NEARBY',distance_m:4},
    {id:'d',label:'Объект',relation_type:'SPATIAL_NEARBY',distance_m:-1},
  ]});
  assert.equal(result.relations.length,0);
  assert.deepEqual(result.neighbors.map(x=>x.distance),['Пересечение геометрий','450 м']);
});
test('reference and canonical identities cannot be confused in requests',()=>{
  assert.deepEqual(objectRelationQuery('ent_hpp_moynak'),{entity_id:'ent_hpp_moynak'});
  assert.deepEqual(objectRelationQuery('national:hydrolakes:131'),{reference_feature_id:'national:hydrolakes:131'});
  assert.deepEqual(objectRelationQuery('national:hydroposts:14002'),{entity_id:'national:hydroposts:14002'});
});
test('reviewed shared-river links preserve local archive evidence without fabricating URLs',()=>{
  const chain=['hpp','station'].map(name=>({source_name:name,canonical_relation_id:`relation-${name}`,
    source_locator:{sheet:'Objects',row:2},source_access:'LOCAL_SOURCE_NO_PUBLISHED_URL',
    source_documents:[{original_filename:`${name}.xlsx`,sha256:'a'.repeat(64)}]}));
  const result=presentObjectRelations({relations:[{id:'local',relation_type:'SHARED_SOURCE_BACKED_CANONICAL_RIVER',
    target_label:'Гидропост',provenance:{source_url:null,evidence_chain:chain}}]});
  assert.equal(result.relations.length,1);
  assert.deepEqual(result.relations[0].sourceUrls,[]);
  assert.equal(result.relations[0].localSources.length,2);
  assert.equal(result.relations[0].localSources[1].documents[0].sha256,'a'.repeat(64));
});
