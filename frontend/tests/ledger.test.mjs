import test from 'node:test';
import assert from 'node:assert/strict';
import { recordPage } from '../src/Dashboard Component/workspace/recordPage.js';
import { changesLedger, publishChange, subscribeToChanges } from '../src/services/ledgerEvents.js';

const fields = {
  text: row => [row.name, row.notes],
  amount: row => row.amount,
  group: row => row.type,
  date: row => row.day,
};
const rows = [
  { name: 'Office', notes: 'April rent', type: 'Rent', day: '2026-04-01', amount: '9999999999999999.98' },
  { name: 'Office', notes: 'May rent', type: 'Rent', day: '2026-05-01', amount: '9999999999999999.99' },
  { name: 'Office', notes: 'Rent refund', type: 'Refund', day: '2026-05-01', amount: '-0.20' },
  { name: 'Offsite', type: 'Rent', amount: '0.01', secret: 'hidden' },
];
const select = filters => recordPage(rows, fields, { query: '', size: 1, page: 1, ...filters });

test('filters the full collection before paging and clamps page after a deletion', () => {
  const result = select({ query: '  RENT   office ', from: '2026-04-01', to: '2026-05-01', selected: 'Rent', page: 5 });
  assert.equal(result.count, 2);
  assert.equal(result.current, 2);
  assert.deepEqual(result.items, [rows[1]]);
  assert.equal(select({ query: 'hidden' }).count, 0);
  assert.equal(select({ from: '2026-05-02', to: '2026-05-01' }).count, 0);
  assert.equal(select({ from: '2026-04-01' }).count, 3);
});

test('sorts exact paise and signed refunds without mutating source order', () => {
  assert.equal(select({ order: 'highest' }).items[0].notes, 'May rent');
  assert.equal(select({ order: 'lowest' }).items[0].amount, '-0.20');
  assert.equal(select({ order: 'latest', size: 5 }).items.at(-1).name, 'Offsite');
  assert.equal(rows[0].notes, 'April rent');
});

test('ledger updates include refunds, approvals and undo but ignore previews and read-only POSTs', () => {
  for (const path of ['/transactions/12/refund', '/entry-changes/3/undo', '/income-allocations/3/approve',
    '/account-transfers', '/loans/1/repayments', '/savings-pockets', '/imports/confirm', '/backup/restore']) {
    assert.ok(changesLedger('POST', path), path);
  }
  for (const path of ['/budget-analysis', '/achievements', '/schedules/process-due',
    '/income-allocations/preview?x=1', '/intelligence/simulator/affordability', '/imports/preview']) {
    assert.equal(changesLedger('POST', path), false, path);
  }
  assert.equal(changesLedger('GET', '/accounts'), false);
  assert.equal(changesLedger('DELETE', '/adjustments/1'), true);
});

test('coalesces changes, isolates tab channels by owner and cleans up listeners', async t => {
  globalThis.window = new EventTarget();
  const events = [];
  const stop = subscribeToChanges('one', () => events.push('refresh'));
  const other = new BroadcastChannel('spendsmart-ledger-two');
  const same = new BroadcastChannel('spendsmart-ledger-one');
  t.after(() => { stop(); other.close(); same.close(); delete globalThis.window; });
  const wait = () => new Promise(resolve => setTimeout(resolve, 120));
  other.postMessage('refresh');
  await wait();
  assert.equal(events.length, 0);
  same.postMessage('refresh');
  await wait();
  assert.equal(events.length, 1);
  publishChange();
  publishChange();
  await wait();
  assert.equal(events.length, 2);
  stop();
  publishChange();
  await wait();
  assert.equal(events.length, 2);
});
