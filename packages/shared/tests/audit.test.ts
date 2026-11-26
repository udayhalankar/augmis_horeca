import {test} from 'node:test';
import assert from 'node:assert/strict';
import {auditChanges,auditLabel,auditValue,auditAction} from '../src/audit';
test('audit comparison shows only changed fields and separates technical counters',()=>{
 const changes=auditChanges({id:'record',enabled:true,version:1,last_run_at:'2026-11-23T10:00:00Z'},{id:'record',enabled:true,version:2,last_run_at:'2026-11-23T11:00:00Z'});
 assert.deepEqual(changes.filter(c=>!c.technical).map(c=>c.label),['Last checked']);assert.equal(changes.find(c=>c.path==='version')?.technical,true);
});
test('nested addresses, removed values, zero and false remain distinguishable',()=>{
 const rows=auditChanges({address:{city:'Pune'},enabled:true,limit:3,note:'Old note'},{address:{city:'Mumbai'},enabled:false,limit:0,note:null});
 assert.equal(rows.find(c=>c.path==='address.city')?.label,'Address → City');assert.equal(auditValue(rows.find(c=>c.path==='enabled')?.after,'enabled'),'No');assert.equal(auditValue(0,'limit'),'0');assert.equal(auditValue(null,'note'),'Not set');
});
test('object key order and role selection order do not produce false changes',()=>{
 assert.deepEqual(auditChanges({roles:['owner','buyer'],address:{city:'Pune',state:'MH'}},{address:{state:'MH',city:'Pune'},roles:['buyer','owner']}),[]);
});
test('creation hides empty fields but retains meaningful defaults',()=>{
 const changes=auditChanges(null,{name:'Cafe Lotus',active:false,quantity:0,note:'',other:null});assert.deepEqual(changes.map(c=>c.path),['name','active','quantity']);
});
test('references use names, protected values stay protected and free text is preserved',()=>{
 const id='bc793c1f-05ae-4ec0-95f7-71d750839f6b';assert.equal(auditValue(id,'product_id',{[id]:'CUP-250 — Paper cup 250 ml'}),'CUP-250 — Paper cup 250 ml');assert.equal(auditValue(id,'product_id'),'Linked record (reference unavailable)');assert.equal(auditValue('[redacted]','password'),'Protected value');assert.equal(auditValue('12345678901234567890.1200','credit_limit'),'12,345,678,901,234,567,890.12');assert.equal(auditValue('00123','code'),'00123');assert.equal(auditValue('LOTUS_CAFE','name'),'LOTUS_CAFE');assert.equal(auditValue('low_inventory','kind'),'Low inventory');
});
test('human labels, events and dates are readable',()=>{
 assert.equal(auditLabel('escalation_hours'),'Escalate after (hours)');assert.equal(auditAction('record.updated'),'Updated');assert.equal(auditAction('auth.login'),'Signed in');assert.match(auditValue('2026-11-23T11:30:00Z','last_run_at'),/2026/);
});
