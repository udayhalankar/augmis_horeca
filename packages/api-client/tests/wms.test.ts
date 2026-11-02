import assert from 'node:assert/strict';
import test from 'node:test';
import {wmsActions,type WmsAction} from '../src/index';
const actions:WmsAction[]=['reserve','release','pick','pack','dispatch'].map(key=>({key,title:key,group:'wms',schema:{},scope:'orders',can_manage:true}));
test('warehouse stages expose only valid stock actions',()=>{
 assert.deepEqual(wmsActions(actions,'orders','credit_approved').map(a=>a.key),['reserve','release']);
 assert.deepEqual(wmsActions(actions,'orders','packed').map(a=>a.key),['release','dispatch']);
 assert.deepEqual(wmsActions(actions,'orders','dispatched'),[]);
 assert.deepEqual(wmsActions(actions.map(a=>({...a,can_manage:false})),'orders','allocated'),[]);
});
test('warehouse transfers and stock variance reviews use their own operation states',()=>{
 const operations:WmsAction[]=['receive-transfer','submit-count','review'].map(key=>({key,title:key,group:'wms',schema:{},scope:'operations',can_manage:true}));
 assert.deepEqual(wmsActions(operations,'operations','in_transit','stock-transfer').map(a=>a.key),['receive-transfer']);
 assert.deepEqual(wmsActions(operations,'operations','counting','cycle-count').map(a=>a.key),['submit-count']);
 assert.deepEqual(wmsActions(operations,'operations','pending_approval','adjustment').map(a=>a.key),['review']);
 assert.deepEqual(wmsActions(operations,'operations','posted','adjustment'),[]);
});
