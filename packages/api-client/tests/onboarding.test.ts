import assert from 'node:assert/strict';
import test from 'node:test';
import {supplierIntake} from '../src/index';

test('public supplier transport keeps recovery credentials out of URLs and JWT login',async()=>{
 const original=globalThis.fetch;const requests:{url:string;init:RequestInit}[]=[];
 globalThis.fetch=async(input,init)=>{requests.push({url:String(input),init:init||{}});return new Response(JSON.stringify({status:'draft'}),{headers:{'content-type':'application/json'}});};
 try{const key='abcdef'.repeat(10)+'1234';await supplierIntake('/api','supplier-one',key,'/application');
  assert.equal(requests[0].url,'/api/public/suppliers/supplier-one/application');assert(!requests[0].url.includes(key));
  const headers=new Headers(requests[0].init.headers);assert.equal(headers.get('X-Onboarding-Key'),key);assert.equal(headers.get('Authorization'),null);
 }finally{globalThis.fetch=original;}
});
test('supplier document uploads preserve browser multipart boundaries',async()=>{
 const original=globalThis.fetch;let captured:RequestInit|undefined;
 globalThis.fetch=async(_url,init)=>{captured=init;return new Response('{}');};
 try{const data=new FormData();data.append('file',new Blob(['%PDF-1.7']),'proof.pdf');await supplierIntake('/api','supplier-one','private-key','/documents?kind=pan&version=2','POST',data);
  assert.equal(captured?.body,data);assert.equal(new Headers(captured?.headers).get('Content-Type'),null);
 }finally{globalThis.fetch=original;}
});
test('public supplier validation reports field errors from the shared API',async()=>{
 const original=globalThis.fetch;globalThis.fetch=async()=>new Response(JSON.stringify({error:{message:'Check fields',fields:[{field:'body.pan',message:'Invalid PAN format'}]}}),{status:422});
 try{await assert.rejects(()=>supplierIntake('/api','supplier-one','key','/application','PUT',{}),/body.pan: Invalid PAN format/);}finally{globalThis.fetch=original;}
});
