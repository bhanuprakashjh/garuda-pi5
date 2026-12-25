'use strict';
// node review.js INBOX [more JSON files or directories]
// Offline and read-only. Do not print operator text into the terminal.
const fs = require('node:fs'), path = require('node:path'), lab = require('./engine');
function review(inputs) {
  const seen = new Map(), results = [];
  function read(p) {
    const ref = path.basename(p);
    try {
      const st = fs.lstatSync(p);
      if (st.isDirectory()) {
        for (const name of fs.readdirSync(p).sort())
          if (/\.json$/i.test(name)) read(path.join(p, name));
        return;
      }
      if (!st.isFile() || st.size > 8e6) throw Error('Expected regular JSON file <= 8 MB');
      const raw = fs.readFileSync(p, 'utf8'), r = JSON.parse(raw);
      if (r?.kind === 'sitl-request') {
        if (st.size > 8192 || r.version !== lab.version || r.map !== 'loop-v1')
          throw Error('Invalid request');
        const plan = require('./route').request(r.cells);
        results.push({ref, status: 'REQUEST', cells: plan.cells});
        return;
      }
      lab.validateReport(r);
      if (seen.has(r.id)) {
        if (seen.get(r.id) !== raw) throw Error('Conflicting report ID');
        results.push({ref, status: 'DUPLICATE'});
        return;
      }
      const item = {ref, id: r.id, site: r.site, test: r.test, kind: r.kind, notes: !!r.notes.trim()};
      if (r.kind === 'simulation') {
        const s = lab.replay(r).summary;
        Object.assign(item, {
          status: s.result === r.expected ? 'MATCH' : 'REVIEW',
          expected: r.expected,
          result: s.result,
          reason: s.reason,
          seconds: s.duration_s,
          travel_m: s.travel_m
        });
      } else
        Object.assign(item, {status: 'MANUAL', context: r.context, result: r.result});
      seen.set(r.id, raw);
      results.push(item);
    } catch (e) {
      results.push(
          {ref, status: 'INVALID', error: e instanceof SyntaxError ? 'Invalid JSON' : e.message})
    }
  }
  inputs.forEach(read);
  return results;
}
if (require.main === module) {
  const rows = review(process.argv.slice(2));
  console.log(JSON.stringify(rows, null, 2));
  if (!rows.length || rows.some(r => r.status === 'INVALID'))
    process.exitCode = 2;
  else if (rows.some(r => r.status === 'REVIEW'))
    process.exitCode = 1;
}
module.exports = review;
