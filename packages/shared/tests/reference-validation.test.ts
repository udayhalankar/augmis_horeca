import assert from 'node:assert/strict';
import test from 'node:test';
import {hasUnselectedReference,UNSELECTED_REFERENCE,enqueueSalesDraft,type SalesLocalDraft,type SalesDraftStore} from '../src/index';
test('reference drafts are rejected before offline order persistence',async()=>{
 let saved=false;const store={list:async()=>[],save:async()=>{saved=true;}} as unknown as SalesDraftStore;
 await assert.rejects(enqueueSalesDraft(store,{user_id:'u',company_id:'c',command_id:'cmd',values:{customer_id:UNSELECTED_REFERENCE+'Cafe'}} as unknown as SalesLocalDraft),/Select existing records/);assert.equal(saved,false);
 assert.equal(hasUnselectedReference({id:'valid',lines:[{product_id:'uuid'}]}),false);
});
