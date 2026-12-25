'use strict';
// Deterministic desktop trainer. Coordinates are quarter-metre cells from the top left.
// Only scan() reads the synthetic room. Validation sees the observed grid and no-go cells.
const RoomLab = (() => {
  const version = 'CHN-INDOOR-1.0', W = 48, H = 40, home = [12, 28],
        sample = [[24, 28], [32, 28], [32, 16]];
  const presets = {
    clear: [[5, 7, 15, 10], [23, 9, 25, 14], [39, 21, 43, 26], [24, 34, 40, 36]],
    wall: [[19, 20, 21, 35], [32, 7, 40, 12], [6, 6, 15, 9]],
    corner: [[22, 9, 24, 20], [22, 9, 33, 11], [36, 26, 43, 30], [4, 18, 7, 22]],
    custom: []
  };
  const faults = ['none', 'blocked', 'vio', 'reset', 'link', 'depth', 'pad', 'battery'];
  const at = (x, y) => y * W + x, distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]) / 4;
  const valid = (p) => Array.isArray(p) && p.length === 2 && p.every(Number.isInteger) && p[0] >= 0 &&
      p[0] < W && p[1] >= 0 && p[1] < H;
  const inside = (x, y, r) => x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3];
  const occupied = (room, x, y) =>
      x <= 0 || y <= 0 || x >= W - 1 || y >= H - 1 || room.some(r => inside(x, y, r));
  const fresh = (preset = 'clear') => ({
    preset,
    partitions: [],
    zones: [],
    stops: sample.map(p => p.slice()),
    scans: [],
    fault: 'none',
    speed: .4,
    buffer: 3
  });
  function validate(c) {
    if (!c || typeof c.preset !== 'string' || !Object.hasOwn(presets, c.preset) ||
        !faults.includes(c.fault) || ![.25, .4, .6].includes(c.speed) || ![2, 3, 4].includes(c.buffer))
      throw Error('Unsupported room or settings');
    for (const k of ['stops', 'scans', 'zones', 'partitions']) {
      if (!Array.isArray(c[k]) || c[k].length > 40) throw Error('Bad ' + k);
      for (const a of c[k]) {
        if (k === 'stops' || k === 'scans') {
          if (!valid(a)) throw Error('Point outside map')
        } else if (
            !Array.isArray(a) || a.length !== 4 || !valid(a.slice(0, 2)) || !valid(a.slice(2)) ||
            a[0] > a[2] || a[1] > a[3])
          throw Error('Invalid rectangle')
      }
    }
    if (c.partitions.length && c.preset !== 'custom') throw Error('Unexpected furniture');
    return c;
  }
  function observe(c) {
    validate(c);
    const room = presets[c.preset].concat(c.partitions), grid = new Uint8Array(W * H);
    if (occupied(room, ...home)) throw Error('The Home cell must be empty.');
    for (const [i, p] of c.scans.entries()) {
      if (i === 0 && (p[0] !== home[0] || p[1] !== home[1])) throw Error('Scan Home first');
      if (i && grid[at(...p)] !== 1) throw Error('Choose a visible clear cell to add a survey view.');
      for (let j = 0; j < 1080; j++) {
        const angle = j * Math.PI / 540, dx = Math.cos(angle), dy = Math.sin(angle);
        for (let d = 0; d <= 28; d += .25) {
          let x = Math.round(p[0] + d * dx), y = Math.round(p[1] + d * dy);
          if (occupied(room, x, y)) {
            grid[at(x, y)] = 2;
            break
          }
          grid[at(x, y)] = 1;
        }
      }
    }
    return grid;
  }
  function check(a, b, grid, c) {
    const steps = Math.ceil(distance(a, b) * 16);
    if (steps < 4) return 'Duplicate stop';
    let unknown = false;
    for (let i = 0; i <= steps; i++) {
      const p = a.map((v, j) => Math.round(v + (b[j] - v) * i / steps));
      for (let x = -c.buffer; x <= c.buffer; x++)
        for (let y = -c.buffer; y <= c.buffer; y++) {
          if (x * x + y * y > c.buffer * c.buffer) continue;
          const u = p[0] + x, v = p[1] + y;
          if (!valid([u, v]) || grid[at(u, v)] === 2) return 'Obstacle';
          if (c.zones.some(r => inside(u, v, r))) return 'Keep-out';
          if (grid[at(u, v)] === 0) unknown = true;
        }
    }
    return unknown ? 'Unknown' : '';
  }
  function simulate(c) {
    const grid = observe(c), events = [], trace = [], legs = [], points = [home, ...c.stops];
    let length = 0, time = 0, why = '', travel = 0;
    const event = (state, point, reason = '') =>
        events.push({time_s: +time.toFixed(2), state, point, reason});
    if (!c.scans.length)
      why = 'Scan required';
    else if (!c.stops.length)
      why = 'Add a waypoint';
    for (let j = 1; j < points.length; j++) {
      const a = points[j - 1], b = points[j], error = c.scans.length ? check(a, b, grid, c) : '';
      legs.push({a, b, error});
      length += distance(a, b);
      if (error && !why) why = error + ' on leg ' + j;
    }
    const frame = (p, phase) => trace.push([+time.toFixed(2), ...p.map(v => +v.toFixed(3)), phase]);
    function finish(result, reason = '') {
      event(result, trace.length ? trace[trace.length - 1].slice(1, 3) : home, reason);
      return {
        grid,
        legs,
        trace,
        summary: {
          result,
          reason,
          clear: grid.filter(v => v === 1).length,
          occupied: grid.filter(v => v === 2).length,
          unknown: grid.filter(v => v === 0).length,
          planned_m: +(length * 2).toFixed(3),
          travel_m: +travel.toFixed(3),
          duration_s: +time.toFixed(2),
          events
        }
      };
    }
    if (why) return finish(c.scans.length ? 'REFUSED' : 'UNSCANNED', why);
    const all = [...points, ...points.slice(0, -1).reverse()];
    frame(home, 'OUT');
    event('OUT', home);
    for (let j = 1; j < all.length; j++) {
      const a = all[j - 1], b = all[j], back = j >= points.length;
      if (j === points.length) {
        event('RETURN CHECK', a);
        if (c.fault === 'blocked') return finish('HOLD', 'Return corridor obstructed');
        event('RETURN', a);
      }
      const fault = check(a, b, grid, c);
      if (fault) return finish('HOLD', fault);
      const d = distance(a, b), n = Math.ceil(d / c.speed * 10);
      for (let k = 1; k <= n; k++) {
        time += d / c.speed / n;
        travel += d / n;
        const p = a.map((v, i) => v + (b[i] - v) * k / n);
        frame(p, back ? 'RETURN' : 'OUT');
        if (!back && travel >= length / 2) {
          if (c.fault === 'vio') return finish('ABORT', 'VIO stale • position unreliable');
          if (c.fault === 'reset') return finish('ABORT', 'Map alignment lost');
          if (c.fault === 'link') return finish('HOLD', 'Operator link lost');
          if (c.fault === 'depth') return finish('HOLD', 'Depth unavailable');
          if (c.fault === 'battery') return finish('HOLD', 'Reserve alert • review recovery');
        }
      }
      event('REACHED', b);
    }
    return c.fault === 'pad' ? finish('HOLD', 'Home pad obstructed') :
                               finish('HOME', 'Return complete • landing excluded');
  }
  function replay(r) {
    if (r?.version !== version || r.kind !== 'simulation')
      throw Error('Choose an indoor simulation report from this version.');
    const actual = simulate(r.plan);
    if (JSON.stringify(actual.summary) !== JSON.stringify(r.summary) ||
        JSON.stringify(actual.trace) !== JSON.stringify(r.trace))
      throw Error('Replay differs from saved result. Retain the original for review.');
    return actual;
  }
  const safeCode = s => typeof s === 'string' && /^[A-Za-z0-9_-]{1,20}$/.test(s);
  function validateReport(r) {
    if (!r || r.version !== version || !['field', 'simulation'].includes(r.kind))
      throw Error('Wrong report format or version');
    if (!safeCode(r.site) || !safeCode(r.test))
      throw Error('Enter a site code and case. Use letters, numbers, hyphens or underscores.');
    if (!safeCode(r.id) || typeof r.created !== 'string' || !Number.isFinite(Date.parse(r.created)) ||
        typeof r.notes !== 'string' || r.notes.length > 1500)
      throw Error('Invalid metadata');
    if (r.kind === 'simulation') {
      if (!['UNSCANNED', 'REFUSED', 'HOME', 'HOLD', 'ABORT', 'UNSURE'].includes(r.expected))
        throw Error('Choose the expected outcome');
    } else {
      if (!['DESK', 'WALK', 'CAMERA'].includes(r.context) ||
          !['OBSERVED', 'BLOCKED', 'INCOMPLETE'].includes(r.result))
        throw Error('Invalid observation');
      for (const k of ['conditions', 'versions', 'measurements', 'hazards', 'notes']) {
        if (typeof r[k] !== 'string' || !r[k].trim() || r[k].length > 1500)
          throw Error('Complete the ' + k + ' field. Enter unknown when unavailable.');
      }
    }
    return r;
  }
  function report(kind, details, data = {}) {
    return validateReport({
      ...details,
      ...data,
      version,
      kind,
      id: Array.from(crypto.getRandomValues(new Uint8Array(6)), v => v.toString(16).padStart(2, '0'))
              .join(''),
      created: new Date().toISOString()
    });
  }
  function download(r, filename) {
    const a = document.createElement('a'),
          url = URL.createObjectURL(new Blob([JSON.stringify(r)], {type: 'application/json'}));
    a.href = url;
    a.download = filename || [r.site, r.test, r.kind, r.id].join('_') + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
    return a.download;
  }
  return {
    report,
    download,
    validateReport,
    version,
    W,
    H,
    home,
    sample,
    presets,
    faults,
    fresh,
    simulate,
    check,
    replay,
    observe,
    at
  };
})();
if (typeof module !== 'undefined') module.exports = RoomLab;
