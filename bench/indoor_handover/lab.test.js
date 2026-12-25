'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'),
      path = require('node:path'), os = require('node:os');
const L = require('./engine'), R = require('./route'), review = require('./review'),
      capture = require('./capture');
function scanned(preset) {
  const c = L.fresh(preset);
  c.scans.push(L.home.slice());
  return c;
}
function record(p) {
  const {summary, trace} = L.simulate(p);
  return L.report(
      'simulation', {test: 'C02-A', site: 'DEMO', expected: 'HOME', notes: ''},
      {plan: p, summary, trace});
}
test('home scan, two-way distance and timing', () => {
  assert.equal(L.simulate(L.fresh()).summary.result, 'UNSCANNED');
  for (const v of [.25, .4, .6]) {
    const p = scanned();
    p.speed = v;
    const {summary: s, trace} = L.simulate(p);
    assert.equal(s.result, 'HOME');
    assert.equal(s.travel_m, 16);
    assert.ok(Math.abs(16 / v - s.duration_s) < .01);
    assert.deepEqual(trace.at(-1).slice(1), [...L.home, 'RETURN']);
  }
});
test('wall and unseen section stop before movement', () => {
  const w = L.simulate(scanned('wall'));
  assert.equal(w.summary.reason, 'Obstacle on leg 1');
  assert.equal(w.trace.length, 0);
  const c = scanned('corner');
  assert.equal(L.simulate(c).summary.reason, 'Unknown on leg 3');
  c.scans.push([32, 28]);
  assert.equal(L.simulate(c).summary.result, 'HOME');
});
test('users cannot see through walls, ignore exclusions or put home in a wall', () => {
  const w = scanned('wall');
  w.scans.push([32, 28]);
  assert.throws(() => L.simulate(w));
  const p = scanned('custom');
  p.zones.push([18, 27, 19, 31]);
  assert.equal(L.simulate(p).summary.reason, 'Keep-out on leg 1');
  p.partitions.push([8, 20, 14, 30]);
  assert.throws(() => L.simulate(p));
});
test('custom partition and duplicate point', () => {
  const p = scanned('custom');
  p.partitions.push([19, 20, 21, 34]);
  assert.equal(L.simulate(p).summary.result, 'REFUSED');
  p.stops = [L.home];
  assert.equal(L.simulate(p).summary.reason, 'Duplicate stop on leg 1');
});
for (const f of L.faults.slice(1))
  test('interrupt ' + f, () => {
    const c = scanned();
    c.fault = f;
    const s = L.simulate(c).summary;
    assert.equal(s.result, ['vio', 'reset'].includes(f) ? 'ABORT' : 'HOLD');
    assert.equal(s.travel_m, f === 'blocked' ? 8 : f === 'pad' ? 16 : 4);
  });
test('reject modified trace, summary, format and bad inputs', () => {
  const r = record(scanned());
  L.replay(r);
  for (const fn
           of [x => x.summary.result = 'HOLD', x => x.trace.pop(), x => x.version = 'bad',
              x => x.plan.speed = 4, x => x.plan.scans[0][0] = 0, x => x.plan.stops = [['bad', 2]],
              x => x.plan.preset = 'toString']) {
    const q = structuredClone(r);
    fn(q);
    assert.throws(() => L.replay(q));
  }
});
test('bulk inbox preserves mismatches, duplicates and invalid files', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'indoor-tests-'));
  t.after(() => fs.rmSync(root, {recursive: true}));
  const r = record(scanned()), q = record(scanned('wall'));
  [r, r, q, {...r, notes: 'collision'}, R.request(R.example), {}, L.report('field', {
    test: 'V1',
    site: 'T1',
    notes: 'ok',
    conditions: 'x',
    versions: 'x',
    measurements: 'x',
    hazards: 'x',
    context: 'WALK',
    result: 'BLOCKED'
  })].forEach((v, i) => fs.writeFileSync(path.join(root, i + '.json'), JSON.stringify(v)));
  assert.deepEqual(
      review([root]).map(x => x.status),
      ['MATCH', 'DUPLICATE', 'REVIEW', 'INVALID', 'REQUEST', 'INVALID', 'MANUAL']);
});
test('limited Gazebo plan and recorded-grid checks', () => {
  assert.deepEqual(R.request(R.example).cells, R.example);
  assert.equal(R.check([[12, 0], [12, 7]]), '');
  for (const c of [
           [], [[0, 0]], [[1, 0]], [[20, 0], [20, 1]], [[1, 3], [4, 4], [5, 5]], [[1.4, 3]], [[0, 18]]])
    assert.throws(() => R.request(c));
});
test('metadata excludes private fields and flags weak capture', () => {
  const r = capture({
    complete: false,
    requested: {out: 'PRIVATE', max_exposure_us: 8000},
    counts: {left: 10},
    exposure_us_max_observed: 30001,
    writer: {errors: ['PRIVATE']}
  });
  assert.equal(r.text.includes('PRIVATE'), false);
  assert.ok(r.issues.includes('incomplete'));
  assert.ok(r.issues.some(x => x.startsWith('exposure')));
});
