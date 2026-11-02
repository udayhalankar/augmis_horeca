import assert from 'node:assert/strict';
import test from 'node:test';
import {ApiError,createApiClient,localReferenceOptions,referenceLookup} from '../src/index';
import {UNSELECTED_REFERENCE} from '@nexahoreca/shared';
test('unfinished optional and nested reference drafts cannot reach the API transport',async()=>{
 let writes=0;const client=createApiClient({baseUrl:'https://api.example',fetcher:async()=>{writes++;return new Response('{}');}});
 await assert.rejects(client.request('/orders','POST',{lines:[{product_id:UNSELECTED_REFERENCE+'existing-uuid-typed-without-selecting'}]}),e=>e instanceof ApiError&&e.code==='reference_selection_required');assert.equal(writes,0);
});
test('local lookups search and hydrate existing selections without admitting arbitrary values',async()=>{
 const rows=[{id:'a',code:'EA',name:'Each'},{id:'b',code:'BOX',name:'Box'}];assert.deepEqual(await localReferenceOptions(rows,'q=ea'),[rows[0]]);assert.deepEqual(await localReferenceOptions(rows,'include=b'),[rows[1]]);assert.deepEqual(await localReferenceOptions(rows,'include=unknown'),[]);
});
test('shared reference resolver keeps customer address context and resource authorization paths',async()=>{
 const urls:string[]=[];const client=createApiClient({baseUrl:'https://api.example',fetcher:async(url)=>{urls.push(String(url));return new Response('[]');}});
 await referenceLookup(client,'sales-addresses?customer_id=c','q=Kitchen&page=1');assert.match(urls[0],/sales\/lookups\/addresses\?customer_id=c&q=Kitchen&page=1$/);
 await referenceLookup(client,'logistics-packed-orders','q=SO');assert.match(urls[1],/logistics\/lookups\/packed-orders\?q=SO$/);
 await referenceLookup(client,'fin-banks','q=Operating&include=bank-id');assert.match(urls[2],/finance\/lookups\/banks\?q=Operating&include=bank-id$/);
});
