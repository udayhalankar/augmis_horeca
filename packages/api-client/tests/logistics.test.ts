import assert from 'node:assert/strict';
import test from 'node:test';
import {logisticsActionAllowed,navigationUrl} from '../src/logistics';
test('navigation destinations preserve hemisphere and longitude without arbitrary URL text',()=>{
 const u=new URL(navigationUrl(-12.97,77.59));assert.equal(u.origin,'https://www.google.com');assert.equal(u.searchParams.get('destination'),'-12.97,77.59');
});
test('physical delivery actions follow exception and terminal states',()=>{
 assert.equal(logisticsActionAllowed('pod','in_transit'),true);assert.equal(logisticsActionAllowed('pod','delivered'),false);
 assert.equal(logisticsActionAllowed('reschedule','partial'),true);assert.equal(logisticsActionAllowed('reschedule','returned'),false);
 assert.equal(logisticsActionAllowed('return','failed'),true);assert.equal(logisticsActionAllowed('return','delivered'),false);
 assert.equal(logisticsActionAllowed('coordinates','arrived'),false);assert.equal(logisticsActionAllowed('cancel-run','started'),false);
});
