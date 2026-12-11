import test from 'node:test';
import assert from 'node:assert/strict';
import {
  comparableTopTen, encodeWeights, expansionReviewUrl, expansionUrl, matchPortfolioLookthrough, verifiedReview,
  type ExpansionPeriod, type ExpansionReviewResponse, type Fund, type Holdings, type IndexEvidence,
  type LookthroughReport,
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

test('lookthrough evidence follows the selected quarter, snapshot and allocation',()=>{
  const holdings = {
    as_of:'2026-12-11',period_end:'2026-09-30',portfolios:{
      requested:{weights:{'513100':'0.25','513500':'0.25','511010':'0.5'}},
    },
  } as Holdings;
  const evidence = {
    status:'verified',asOf:holdings.as_of,periodEnd:holdings.period_end,
    observedAt:'2026-12-11T19:03:07.034382+08:00',
    portfolios:{requested:{weights:{'513500':'0.2500','513100':'0.25','511010':'0.500'}}},
  } as LookthroughReport;
  assert.equal(matchPortfolioLookthrough(evidence,holdings,'requested'),evidence.portfolios.requested);
  assert.equal(matchPortfolioLookthrough({...evidence,asOf:'2026-12-12'},holdings,'requested'),undefined);
  assert.equal(matchPortfolioLookthrough({...evidence,periodEnd:'2026-12-31'},holdings,'requested'),undefined);
  assert.equal(matchPortfolioLookthrough({...evidence,status:'not_yet_available'},holdings,'requested'),undefined);
  assert.equal(matchPortfolioLookthrough(evidence,holdings,'hk_equity'),undefined);
  const wrong = {...evidence,portfolios:{requested:{...evidence.portfolios.requested!,weights:{
    ...evidence.portfolios.requested!.weights,'513500':'0.3',
  }}}};
  assert.equal(matchPortfolioLookthrough(wrong,holdings,'requested'),undefined);
  const url = new URL(expansionUrl('lookthrough',holdings.as_of,'513100:0.25,513500:0.25,511010:0.5',
    evidence.observedAt),'https://etf.test');
  assert.equal(url.pathname,'/api/v1/research/etf-expansion/lookthrough');
  assert.equal(url.searchParams.get('observedAt'),evidence.observedAt);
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
