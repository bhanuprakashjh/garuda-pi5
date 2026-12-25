'use strict';
const Route = (() => {
  const map = typeof require === 'function' ? require('./measured') : measured;
  const version = 'CHN-INDOOR-1.0';
  const example = [[9, 0], [9, -6]];
  function check(cells) {
    let distance = 0, start = [0, 0], bad = '';
    if (!Array.isArray(cells) || cells.length > 2) return 'Use one or two stops';
    if (!cells.length) return 'Add a stop';
    for (const p of cells) {
      if (!Array.isArray(p) || p.length !== 2 || !p.every(i => Number.isInteger(i) && Math.abs(i) <= 20))
        return 'Choose points within 4 m';
      const [dx, dy] = p.map((v, i) => v - start[i]), len = Math.hypot(dx, dy),
                 steps = Math.ceil(len * 2.5);
      if (len < 2 || p[0] === 0 && p[1] === 0) return 'Allow at least 0.4 m per leg. Home is automatic.';
      distance += len;
      if (distance > 20) return 'Outbound length exceeds 4 m';
      for (let i = 0; i <= steps; i++) {
        const x = Math.round(start[0] + i * dx / steps), y = Math.round(start[1] + i * dy / steps);
        for (let a = -3; a <= 3; a++)
          for (let b = -3; b <= 3; b++) {
            if (a * a + b * b > 9) continue;
            const value = map[y + b + 40][x + a + 40];
            if (value === '2') return 'Obstacle inside corridor';
            if (value !== '1') bad = 'Unknown inside corridor';
          }
      }
      start = p;
    }
    return bad;
  }
  function request(cells) {
    const reason = check(cells);
    if (reason) throw Error(reason);
    return {version, kind: 'sitl-request', map: 'loop-v1', cells};
  }
  return {example, check, request};
})();
if (typeof module !== 'undefined') module.exports = Route;
