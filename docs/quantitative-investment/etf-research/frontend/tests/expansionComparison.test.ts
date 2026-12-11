import test from 'node:test';
import assert from 'node:assert/strict';
import {
  drawdownEndpoint, matchesDrawdownWindow, matchesWorstWindow, recoveryLabel, worstEndpoint,
  type CommonCohort, type Comparison, type DrawdownReplay, type WorstWindow,
} from '../src/expansionComparison.ts';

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

test('the deepest drawdown replay is bound to its common sample and chosen side',()=>{
  const url = new URL(drawdownEndpoint('csi_500',1,'reference'),'https://test.example');
  assert.equal(url.pathname,'/api/v1/research/etf-expansion/drawdown-window');
  assert.deepEqual(Object.fromEntries(url.searchParams),{case:'csi_500',years:'1',side:'reference'});

  const deepest = {
    start:details.start,end:details.end,peak:details.start,trough:details.end,
    recovery:null,trough_to_recovery_sessions:null,observed_since_trough_sessions:0,
    max_drawdown:'-0.075',
  };
  const cohort:CommonCohort = {windowCount:226,comparisonCount:7,comparisons:{
    csi_500:{candidate:{deepestWindow:{...deepest,start:'2025-01-01'}},reference:{deepestWindow:deepest}},
  }};
  const replay:DrawdownReplay = {
    ...details,side:'reference',commonCount:226,summary:{candidate:deepest,reference:deepest},
  };
  const matches = (input:DrawdownReplay) => matchesDrawdownWindow(input,cohort,'csi_500',1,'reference');
  assert.equal(matches(replay),true);
  assert.equal(matches({...replay,side:'candidate'}),false);
  assert.equal(matches({...replay,commonCount:485}),false);
  assert.equal(matches({...replay,summary:{...replay.summary,reference:{...deepest,peak:details.end}}}),false);
  assert.equal(matches({...replay,summary:{...replay.summary,candidate:{...deepest,max_drawdown:'-0.07'}}}),false);
  assert.equal(matches({...replay,lines:{...replay.lines,candidate:[points[0]!,{...points[1]!,date:'2026-01-03'}]}}),false);
  assert.equal(matchesDrawdownWindow(replay,cohort,'short_government',1,'reference'),false);
});

test('reports observed time without converting non-recovery into a recovery date',()=>{
  assert.equal(recoveryLabel({
    recovery:null,trough_to_recovery_sessions:null,observed_since_trough_sessions:17,
  }),'期末未恢复（谷底后已观察 17 日）');
  assert.equal(recoveryLabel({
    recovery:'2026-02-11',trough_to_recovery_sessions:9,observed_since_trough_sessions:null,
  }),'2026-02-11（谷底后 9 日）');
});
