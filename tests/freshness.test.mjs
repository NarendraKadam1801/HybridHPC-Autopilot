import test from 'node:test';
import assert from 'node:assert/strict';
import { current } from '../hpc-dashboard/src/freshness.mjs';

function reading() {
  return {received: true, started: 1000, nodes: {worker: {ttl: 5, age: 2}},
    health: {worker: {ttl: 5, status: 'IDLE'}},
    fabric: {ttl: 15, target_ttl: 5, nfs_ttl: 3, targets: ['ok'], nfs: [1]}};
}

test('fresh data ages without mutating input', () => {
  const raw = reading();
  assert.equal(current(raw, 3000).nodes.worker.age, 4);
  assert.equal(raw.nodes.worker.age, 2);
});
test('expired node reading is removed and health is stale', () => {
  const value = current(reading(), 6000);
  assert.equal(value.nodes.worker, undefined);
  assert.equal(value.health.worker.status, 'STALE');
});
test('expired NFS measurement is removed while target is fresh', () => {
  const value = current(reading(), 4000);
  assert.equal(value.fabric.nfs, undefined);
  assert.deepEqual(value.fabric.targets, ['ok']);
});
test('expired target removes target and NFS data', () => {
  const value = current(reading(), 6000);
  assert.equal(value.fabric.targets, undefined);
  assert.equal(value.fabric.nfs, undefined);
});
test('old or future received snapshots produce error', () => {
  assert.deepEqual(current(reading(), 16000), {error: true});
  assert.deepEqual(current(reading(), 999), {error: true});
});
test('unreceived input remains unchanged', () => {
  const raw = {received: false};
  assert.strictEqual(current(raw, 1000), raw);
});
