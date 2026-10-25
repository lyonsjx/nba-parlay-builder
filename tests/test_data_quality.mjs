import test from 'node:test';import assert from 'node:assert/strict';import {qualityView} from '../web/data-quality.mjs';
const now=Date.parse('2026-10-25T05:00:00Z'),at=new Date(now).toISOString();
test('unknown and malformed monitoring data never becomes healthy',()=>{for(const value of [null,{}, {status:'bogus',generatedAt:at}])assert.equal(qualityView(value,now).status,'unknown');});
test('all five quality states retain their meaning with a current observation',()=>{for(const status of ['healthy','degraded','incomplete','unavailable','unknown'])assert.equal(qualityView({status,generatedAt:at},now).status,status);});
test('stale and future health data is unknown',()=>{for(const offset of [-181000,121000])assert.equal(qualityView({status:'healthy',generatedAt:new Date(now+offset).toISOString()},now).status,'unknown');});
test('attention counts do not count healthy checks as failures',()=>{assert.equal(qualityView({status:'incomplete',generatedAt:at,checks:[{status:'healthy'},{status:'unknown'},{status:'degraded'}]},now).attention,2);});
