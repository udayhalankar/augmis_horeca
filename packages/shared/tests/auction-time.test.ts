import {test} from 'node:test';
import assert from 'node:assert/strict';
import {auctionInstant,auctionWallTime} from '../src/auction-time';

test('auction wall times round-trip independently of the browser timezone',()=>{
  assert.equal(auctionInstant('2027-01-05T10:00','Asia/Kolkata'),'2027-01-05T04:30:00.000Z');
  assert.equal(auctionInstant('2027-01-05T10:00','Asia/Riyadh'),'2027-01-05T07:00:00.000Z');
  assert.equal(auctionWallTime('2027-01-05T04:30:00Z','Asia/Kolkata'),'2027-01-05T10:00');
});
test('auction scheduling rejects invalid zones and missing/ambiguous DST wall times',()=>{
  assert.throws(()=>auctionInstant('2027-01-05T10:00','Invalid/Zone'));
  assert.throws(()=>auctionInstant('2026-03-08T02:30','America/New_York'),/missing or ambiguous/);
  assert.throws(()=>auctionInstant('2026-11-01T01:30','America/New_York'),/missing or ambiguous/);
  assert.throws(()=>auctionInstant('2027-02-30T10:00','Asia/Kolkata'));
});
