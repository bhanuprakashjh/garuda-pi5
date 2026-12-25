'use strict';
// Printable test card A and B fixtures. Generate into an empty, new directory.
const L = require('./engine'), fs = require('node:fs'), path = require('node:path');
const out = process.argv[2];
fs.mkdirSync(out);
for (let i = 1; i <= 15; i++) {
  const p = L.fresh(({3: 'wall', 4: 'corner', 5: 'corner', 7: 'custom'})[i] || 'clear');
  if (i !== 1) p.scans.push([...L.home]);
  if (i === 5) p.scans.push([32, 28]);
  if (i === 6) p.zones.push([18, 26, 20, 30]);
  if (i === 7) p.partitions.push([19, 20, 21, 34]);
  if (i === 8) p.stops = [[...L.home]];
  if (i >= 9) p.fault = ['blocked', 'vio', 'reset', 'depth', 'link', 'pad', 'battery'][i - 9];
  const test = 'C' + String(i).padStart(2, '0') + '-EXAMPLE';
  const expected = ({1: 'UNSCANNED', 2: 'HOME', 5: 'HOME', 10: 'ABORT', 11: 'ABORT'})[i] ||
      (i >= 9 ? 'HOLD' : 'REFUSED');
  const {summary, trace} = L.simulate(p);
  if (summary.result !== expected) throw Error('Unexpected fixture result ' + test);
  const r = {
    version: L.version,
    kind: 'simulation',
    site: 'DEMO',
    test,
    expected,
    notes: 'Illustrative test card. Exclude from field returns.',
    id: 'DEMO-' + i,
    created: '2026-12-25T00:00:00Z',
    plan: p,
    summary,
    trace
  };
  L.replay(L.validateReport(r));
  fs.writeFileSync(path.join(out, test + '.json'), JSON.stringify(r));
}
