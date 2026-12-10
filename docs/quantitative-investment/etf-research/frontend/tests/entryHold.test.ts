import test from 'node:test';
import assert from 'node:assert/strict';
import {defaultReference, explain, indicatorValue, order, referenceQuery, type Close, type Signal} from '../src/entryHold.ts';

const held: Close = {
  date: '2023-01-06', equity: 100000, drawdown: 0, stock: 12400, bond: 300, cash: 0,
  availableCash: 0, receivables: 0, regime: 'balanced', transition: 'hold',
  passed: false, holding: true, orders: [],
};
const signal: Signal = {
  date: held.date, votes: 3, volumeRatio: 0.7986, return: 0.00397,
  k: 20, d: 30, trend120: 0.01, relative60: 0.02, vol20: 0.2,
};

test('explanations use actual holdings when an exit order was blocked', () => {
  for (const [daily, entry] of [['volume_daily', 'both_entry'], ['kdj_daily', 'kdj_entry']] as const) {
    assert.match(explain(daily, {...held, regime: 'bonds'}, signal), /条件未满足/);
    assert.match(explain(entry, held, signal), /持有期只看基础票/);
    assert.match(explain(entry, {...held, stock: 0, holding: false}, signal), /条件未满足/);
    assert.match(explain(entry, held, {...signal, votes: 1}), /1 项/);
  }
});

test('each study model opens against a distinct valid reference', () => {
  for (const id of order) {
    assert.ok(order.includes(defaultReference[id]));
    assert.notEqual(defaultReference[id], id);
  }
  assert.equal(defaultReference.both_entry, 'volume_daily');
  assert.equal(defaultReference.kdj_entry, 'kdj_daily');
});

test('one-time allocations describe actual fills after a blocked first opening', () => {
  const cashOnly = {...held, stock: 0, bond: 0, holding: false};
  assert.match(explain('bonds', cashOnly, signal), /未成交.*现金/);
  assert.match(explain('balanced', cashOnly, signal), /未成交.*现金/);
  assert.match(explain('balanced', {...cashOnly, stock: 100}, signal), /仅股票/);
  assert.match(explain('balanced', {...cashOnly, bond: 100}, signal), /仅国债/);
  assert.match(explain('bonds', {...cashOnly, transition: 'initial'}, signal), /首次建仓$/);
});

test('changing the reference keeps the selected trading day in the same worst window', () => {
  const query = referenceQuery({model: 'bonds', year: '1'}, 'both_entry', '2025-09-23');
  assert.deepEqual(query, {model: 'bonds', year: '1', reference: 'both_entry', day: '2025-09-23'});
});

test('observed near-threshold trend and volume stay visibly above their cutoffs', () => {
  assert.equal(indicatorValue('0.0000064592689501582736', '%'), '0.0006%');
  assert.equal(indicatorValue(1.0002347267924792, '倍'), '1.0002 倍');
});
