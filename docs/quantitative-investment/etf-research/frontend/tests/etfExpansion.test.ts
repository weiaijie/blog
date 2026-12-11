import test from 'node:test';
import assert from 'node:assert/strict';
import {
  comparableTopTen, encodeWeights, expansionReviewUrl, expansionUrl, verifiedReview,
  type ExpansionPeriod, type ExpansionReviewResponse, type Fund, type IndexEvidence,
} from '../src/etfExpansion.ts';

test('custom percentages reach Agent as exact fractional weights', () => {
  const weights = encodeWeights([
    {code:'513100',percent:'33.3333'},
    {code:'513500',percent:'33.3333'},
    {code:'511010',percent:'33.3334'},
  ],['513100','513500','511010']);
  const url = new URL(expansionUrl('holdings','2026-12-11',weights), 'https://etf.test');
  assert.equal(url.pathname,'/api/v1/research/etf-expansion/holdings');
  assert.equal(url.searchParams.get('asOf'),'2026-12-11');
  assert.equal(url.searchParams.get('weights'),'511010:0.333334,513100:0.333333,513500:0.333333');
});

test('rejects invalid percentages before fetching and preserves explicit weights', () => {
  const allowed = ['510300','511010'];
  assert.equal(encodeWeights([{code:'510300',percent:'100'}],allowed),'510300:1');
  for (const percent of ['0','100.0001','1e2','100.00000','-20','99.9999'])
    assert.throws(()=>encodeWeights([{code:'510300',percent}],allowed));
  assert.throws(()=>encodeWeights([{code:'510300',percent:'50'},{code:'510300',percent:'50'}],allowed), /只能填写一次/);
  assert.throws(()=>encodeWeights([{code:'999999',percent:'100'}],allowed), /请选择/);
});

test('index comparison exposes only matched date and verified rows with published fund weights', () => {
  const fund = {positions:[{code:'GOOG',nav_fraction:'0.0258'}]} as Fund;
  const index = {status:'verified',weightDate:'2026-09-30',top10:[
    {rank:1,ticker:'GOOG',name:'Alphabet C',weightPercent:'2.86'},
    {rank:2,ticker:'MSFT',name:'Microsoft',weightPercent:'5.78'},
  ]} as IndexEvidence;
  assert.equal(comparableTopTen(fund,index,'2026-09-30')[0]?.fundFraction,.0258);
  assert.equal(comparableTopTen(fund,index,'2026-09-30')[1]?.fundFraction,null);
  assert.deepEqual(comparableTopTen(fund,index,'2026-11-30'),[]);
  assert.deepEqual(comparableTopTen(fund,{...index,status:'wrong_weight_date'},'2026-09-30'),[]);
});

test('a sealed review uses the same period and observation clock as Agent', () => {
  const observedAt = '2026-12-19T11:30:00+08:00';
  const url = new URL(expansionReviewUrl(2,observedAt),'https://etf.test');
  assert.equal(url.pathname,'/api/v1/research/etf-expansion/review');
  assert.deepEqual(Object.fromEntries(url.searchParams),{period:'2',asOf:observedAt});
});

test('requires matching and published evidence before exposing a detailed review', () => {
  const sessions = ['2026-12-11','2026-12-14','2026-12-15','2026-12-16','2026-12-17'];
  const status = {
    state:'sealed', dueAt:null, sealedAt:'2026-12-18T11:00:00+08:00',
    reportSha256:'a'.repeat(64),manifestSha256:'b'.repeat(64),
  } as const;
  const expected:ExpansionPeriod = {review:1,sessions,schedulePairs:5,reviewStatus:status};
  const result = {
    ...status,period:1,sessions,report:{period:1,sessions,days:sessions.map(day=>({day}))},
  } as ExpansionReviewResponse;
  assert.equal(verifiedReview(result,expected),result.report);
  assert.equal(verifiedReview({...result,report:null},expected),undefined);
  assert.equal(verifiedReview({...result,manifestSha256:'c'.repeat(64)},expected),undefined);
  assert.equal(verifiedReview(result,{...expected,review:2}),undefined);
  assert.equal(verifiedReview({...result,sessions:[...sessions].reverse()},expected),undefined);
  assert.equal(verifiedReview(result,{...expected,reviewStatus:{...status,state:'awaiting_seal'} }),undefined);
});
