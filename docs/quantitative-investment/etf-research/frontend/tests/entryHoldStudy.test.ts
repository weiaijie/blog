import test from 'node:test';
import assert from 'node:assert/strict';
import {chooseStudy, isCalendarDate, recoveryText, studyDetailUrl, studyEntriesUrl, studySummaryUrl} from '../src/entryHoldStudy.ts';

test('both study ranges have fixed admitted boundaries and stable reference defaults', () => {
  assert.deepEqual(chooseStudy({}), {
    scope:'extended', fees:'base', model:'both_entry', reference:'volume_daily',
    start:'2019-03-20', end:'2026-11-27',
  });
  assert.deepEqual(chooseStudy({scope:'original', fees:'high', model:'kdj_entry'}), {
    scope:'original', fees:'high', model:'kdj_entry', reference:'kdj_daily',
    start:'2022-03-30', end:'2026-11-27',
  });
});

test('invalid shared selections do not silently fall back to different fees or dates', () => {
  for (const query of [
    {fees:'mid'}, {scope:'v5'}, {model:'unknown'}, {reference:['bonds','base']},
    {reference:'both_entry'}, {start:'2019-03-19'},
    {scope:'original', start:'2022-03-29'}, {end:'2026-11-28'},
    {start:'2024-02-30'}, {start:'2024-03-01', end:'2024-03-01'},
  ]) assert.equal(chooseStudy(query), null, JSON.stringify(query));
  assert.equal(isCalendarDate('2024-02-29'), true);
  assert.equal(isCalendarDate('2025-02-29'), false);
});

test('agent links carry the exact report and account replay settings', () => {
  const pick = chooseStudy({scope:'extended', fees:'low', model:'base', reference:'bonds',
    start:'2019-06-03', end:'2020-06-03'})!;
  for (const [route, path] of [[studySummaryUrl(pick),'entry-hold-study'],
      [studyEntriesUrl(pick),'entry-hold-study-entries']] as const) {
    const url = new URL(route, 'https://example.test');
    assert.equal(url.pathname, '/api/v6/backtest/' + path);
    assert.deepEqual(Object.fromEntries(url.searchParams), {scope:'extended', fees:'low'});
  }
  const detail = new URL(studyDetailUrl(pick), 'https://example.test');
  assert.equal(detail.pathname, '/api/v6/backtest/entry-hold-study-detail');
  assert.deepEqual(Object.fromEntries(detail.searchParams), pick);
});

test('recovery uses the known horizon for an unrecovered drawdown', () => {
  const stats = {
    drawdownPeak:'2022-10-20', drawdownLow:'2022-10-31', drawdownRecovery:null,
    peakToRecoverySessions:null, troughToRecoverySessions:null, observedSinceTroughSessions:4,
    pnl:1, maxDrawdown:-0.025, commission:5, slippage:1, trades:1, exits:0,
    quickReentries:0, stockHoldingDays:14, observations:20, stockExposure:.5,
  };
  assert.match(recoveryText(stats,'2022-11-04'), /2022-11-04 未恢复.*4 个交易日/);
  assert.match(recoveryText({...stats, drawdownRecovery:'2022-11-04', troughToRecoverySessions:4},'2022-11-04'), /2022-11-04 恢复前高.*4 个交易日/);
  assert.equal(recoveryText({...stats, drawdownPeak:null, drawdownLow:null},'2022-11-04'),'无回撤');
});
