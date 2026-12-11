import test from 'node:test';
import assert from 'node:assert/strict';
import {matchesWorstWindow, recoveryLabel, worstEndpoint, type Comparison, type WorstWindow} from '../src/expansionComparison.ts';

const comparison = {
  name:'csi_500', periods:{candidate:{1:{worstStart:'2025-01-02',worstEnd:'2026-01-02'}}},
} as Comparison;
const points = [
  {date:'2025-01-02',equity:'100000',drawdown:'0'},
  {date:'2026-01-02',equity:'92500',drawdown:'-0.075'},
];
const details:WorstWindow = {
  comparison:'csi_500', duration:1, start:'2025-01-02',end:'2026-01-02',
  lines:{candidate:points,reference:points},orders:{candidate:[],reference:[]},
};

test('links to the candidate case and exact duration',()=>{
  const url=new URL(worstEndpoint('csi_500',1),'https://test.example');
  assert.equal(url.pathname,'/api/v1/research/etf-expansion/worst-window');
  assert.deepEqual(Object.fromEntries(url.searchParams),{case:'csi_500',years:'1'});
});

test('both paths must share dates with the sealed candidate worst result',()=>{
  assert.equal(matchesWorstWindow(details,comparison,1),true);
  assert.equal(matchesWorstWindow({...details,comparison:'csi_1000'},comparison,1),false);
  assert.equal(matchesWorstWindow({...details,end:'2026-01-03'},comparison,1),false);
  assert.equal(matchesWorstWindow({...details,lines:{...details.lines,reference:[
    points[0]!,{...points[1]!,date:'2026-01-03'},
  ]}},comparison,1),false);
  assert.equal(matchesWorstWindow({...details,lines:{...details.lines,reference:[
    points[0]!,{...points[1]!,equity:'Infinity'},
  ]}},comparison,1),false);
});

test('reports observed time without converting non-recovery into a recovery date',()=>{
  assert.equal(recoveryLabel({
    recovery:null,trough_to_recovery_sessions:null,observed_since_trough_sessions:17,
  }),'期末未恢复（谷底后已观察 17 日）');
  assert.equal(recoveryLabel({
    recovery:'2026-02-11',trough_to_recovery_sessions:9,observed_since_trough_sessions:null,
  }),'2026-02-11（谷底后 9 日）');
});
