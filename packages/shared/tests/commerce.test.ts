import assert from "node:assert/strict";
import test from "node:test";
import { addCartQuantity } from "../src/index.ts";
test("cart quantities preserve UOM decimal precision when adding repeated products",()=>{assert.equal(addCartQuantity("0.1","0.2"),"0.3");assert.equal(addCartQuantity("12.0001","0.0002"),"12.0003");assert.equal(addCartQuantity("999999998","1"),"999999999");});
test("cart quantities reject invalid values and supported-quantity overflow",()=>{for(const qty of ["-1","NaN","1.00001","1e9",""])assert.throws(()=>addCartQuantity("0",qty));assert.throws(()=>addCartQuantity("999999999","0.0001"));assert.throws(()=>addCartQuantity("0","0"));});
