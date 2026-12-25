'use strict';
(() => {
  const L = RoomLab, $ = id => document.getElementById(id), canvas = $('map'),
        g = canvas.getContext('2d');
  const tools = [...document.querySelectorAll('[data-mode]')], copy = x => JSON.parse(JSON.stringify(x));
  let plan = L.fresh(), trial, mode = 'stops', history = [], corner = null, frame = -1, running = false,
      done = false, timer;
  const notice = s => $('notice').textContent = s;
  const px = n => n * 24 + 12, center = a => a.slice(0, 2).map(px);
  function stroke(points, col, width = 4, dash = []) {
    g.strokeStyle = col;
    g.lineWidth = width;
    g.setLineDash(dash);
    g.beginPath();
    points.forEach((a, i) => i ? g.lineTo(...center(a)) : g.moveTo(...center(a)));
    g.stroke();
    g.setLineDash([]);
  }
  function dot(a, label, col, r = 19) {
    const [x, y] = center(a);
    g.fillStyle = col;
    g.beginPath();
    g.arc(x, y, r, 0, 7);
    g.fill();
    g.fillStyle = '#071b27';
    g.font = 'bold 23px system-ui';
    g.textAlign = 'center';
    g.textBaseline = 'middle';
    g.fillText(label, x, y);
  }
  function draw() {
    const {grid, legs, trace} = trial;
    for (let y = 0; y < L.H; y++)
      for (let x = 0; x < L.W; x++) {
        g.fillStyle = ['#253649', '#1b615b', '#f2a961'][grid[L.at(x, y)]];
        g.fillRect(x * 24, y * 24, 24, 24);
      }
    for (const [k, col] of [['partitions', '#f2a961'], ['zones', '#f46f88']]) {
      if (k === 'partitions' && plan.scans.length) continue;
      for (const [a, b, c, d] of plan[k]) {
        g.fillStyle = col + '99';
        g.fillRect(a * 24, b * 24, (c - a + 1) * 24, (d - b + 1) * 24);
        g.strokeStyle = col;
        g.lineWidth = 3;
        g.strokeRect(a * 24, b * 24, (c - a + 1) * 24, (d - b + 1) * 24);
      }
    }
    for (let i = 0; i < L.W; i += 4) stroke([[i, 0], [i, L.H]], '#ffffff25', 1.5);
    for (let i = 0; i < L.H; i += 4) stroke([[0, i], [L.W, i]], '#ffffff25', 1.5);
    g.lineCap = 'round';
    for (const l of legs) stroke([l.a, l.b], l.error ? '#ff888c30' : '#aad0ff22', 48 * plan.buffer);
    for (const l of legs) stroke([l.a, l.b], l.error ? '#ff9095' : '#8ccaff', 6, [12, 12]);
    if (frame >= 0) stroke(trace.slice(0, frame + 1).map(f => f.slice(1, 3)), '#72efd7', 8);
    for (const p of plan.scans.slice(1)) {
      g.strokeStyle = '#e2fff9';
      g.lineWidth = 4;
      g.beginPath();
      g.arc(...center(p), 26, 0, 7);
      g.stroke()
    }
    plan.stops.forEach((p, i) => dot(p, i + 1, '#abd9ff'));
    dot(L.home, 'H', '#76f8d6', 22);
    if (corner) dot(corner, '+', '#ff8196');
    if (frame >= 0) {
      g.beginPath();
      g.arc(...center(trace[frame].slice(1, 3)), 29, 0, 7);
      g.lineWidth = 7;
      g.strokeStyle = '#fff';
      g.stroke()
    }
  }
  function display() {
    const {summary: s, trace} = trial, f = trace[frame], scanned = plan.scans.length > 0;
    const status = done                    ? s.result :
        running                            ? f[3] :
        s.result === 'REFUSED' || !scanned ? s.result :
                                             'READY';
    $('status').textContent = status;
    $('status').style.color =
        ['HOME', 'RETURN', 'OUT', 'READY'].includes(status) ? '#76f8d6' : '#ffbe81';
    $('reason').textContent = running ? 'Playback at 5×' :
        done || status !== 'READY'    ? s.reason :
                                        'Outbound and reverse route checked';
    $('meters').textContent =
        s.planned_m.toFixed(2) + ' m planned' + (f ? '  /  ' + f[0].toFixed(1) + ' s elapsed' : '');
    $('counts').textContent =
        s.clear + ' clear · ' + s.occupied + ' occupied · ' + s.unknown + ' unknown  /  Events';
    $('events').replaceChildren(...s.events.filter(e => done || (running && e.time_s <= f[0])).map(e => {
      const li = document.createElement('li');
      li.textContent = e.time_s + ' s   ' + e.state + '   ' + e.reason;
      return li;
    }));
    draw();
  }
  function refresh() {
    $('room').value = plan.preset;
    for (const k of ['fault', 'speed', 'buffer']) $(k).value = plan[k];
    const scanned = plan.scans.length > 0, custom = plan.preset === 'custom';
    const msg = {
      scans:
          'Click a green cell to simulate another handheld survey view. Try waypoint 2 in Blind corner.',
      stops:
          'Click the map to append a waypoint. The shaded corridor includes the grid radius. Home is automatic.',
      zones: 'Click opposite corners of a keep-out rectangle.',
      partitions: 'Click opposite corners of a solid object. Partitions lock after the first scan.'
    };
    $('tip').textContent = corner ?
        'Click the second corner or choose a tool to cancel.' :
        !scanned && mode === 'stops' ?
        'Scan Home to reveal this room. The three numbered stops form a sample route.' +
            (custom ? ' Add partitions first.' : '') :
        msg[mode];
    for (const b of tools) {
      b.classList.toggle('active', b.dataset.mode === mode);
      b.disabled = (b.dataset.mode === 'partitions' && (!custom || scanned)) ||
          (b.dataset.mode === 'scans' && !scanned);
    }
    $('scan').disabled = scanned;
    $('undo').disabled = !history.length && !corner;
    $('go').textContent = running ? 'Stop playback' : done ? 'Replay at 5×' : 'Run at 5×';
    $('save').disabled = !done;
    $('finish').disabled = done;
    display();
  }
  function edit(fn, reset = false) {
    try {
      const next = copy(plan);
      fn(next);
      const result = L.simulate(next);
      if (reset)
        history = [];
      else
        history.push(plan);
      plan = next;
      trial = result;
      frame = -1;
      running = done = false;
      cancelAnimationFrame(timer);
      corner = null;
      notice('');
      $('notes').value = '';
      $('expected').value = '';
      $('test').value = '';
      if (reset || mode === 'partitions' && plan.scans.length || mode === 'scans' && !plan.scans.length)
        mode = 'stops';
    } catch (e) {
      notice(e.message);
      corner = null
    }
    refresh();
  }
  function reset() {
    edit(c => Object.assign(c, L.fresh($('room').value)), true)
  }
  $('room').onchange = $('reset').onclick = reset;
  $('scan').onclick = () => edit(c => c.scans.push(L.home.slice()));
  $('sample').onclick = () => edit(c => c.stops = copy(L.sample));
  $('clear').onclick = () => edit(c => c.stops = []);
  $('undo').onclick = () => {
    if (corner) {
      corner = null;
      refresh()
    } else if (history.length) {
      const p = history.pop();
      edit(c => Object.assign(c, p));
      history.pop();
      refresh()
    }
  };
  for (const k of ['speed', 'buffer', 'fault'])
    $(k).onchange = () => edit(c => c[k] = k === 'fault' ? $(k).value : +$(k).value);
  for (const b of tools)
    b.onclick = () => {
      corner = null;
      mode = b.dataset.mode;
      refresh()
    };
  function cell(e) {
    const r = canvas.getBoundingClientRect();
    return [
      Math.floor((e.clientX - r.left) * L.W / r.width), Math.floor((e.clientY - r.top) * L.H / r.height)
    ];
  }
  canvas.onmousemove = e => {
    const [x, y] = cell(e);
    $('coord').textContent =
        'E ' + ((x - 12) / 4).toFixed(2) + '  /  N ' + ((28 - y) / 4).toFixed(2) + ' m'
  };
  canvas.onmouseleave = () => $('coord').textContent = '12 × 10 m  /  grid 1 m';
  canvas.onclick = e => {
    const p = cell(e);
    if (mode === 'stops' || mode === 'scans')
      edit(c => c[mode].push(p));
    else if (!corner) {
      corner = p;
      refresh()
    } else
      edit(
          c => c[mode].push(
              [...p.map((n, i) => Math.min(n, corner[i])), ...p.map((n, i) => Math.max(n, corner[i]))]));
  };
  function finish() {
    cancelAnimationFrame(timer);
    running = false;
    done = true;
    frame = trial.trace.length - 1;
    refresh();
  }
  $('finish').onclick = finish;
  $('go').onclick = () => {
    if (running) {
      cancelAnimationFrame(timer);
      frame = -1;
      running = false;
      refresh();
      return
    }
    if (!trial.trace.length) {
      finish();
      return
    }
    const t = performance.now();
    frame = 0;
    done = false;
    running = true;
    corner = null;
    refresh();
    function next(now) {
      while (frame + 1 < trial.trace.length && trial.trace[frame + 1][0] <= (now - t) / 200) frame++;
      if (frame + 1 === trial.trace.length) {
        finish();
        return
      }
      display();
      timer = requestAnimationFrame(next);
    }
    timer = requestAnimationFrame(next);
  };
  const details = () =>
      Object.fromEntries(['site', 'test', 'expected', 'notes'].map(k => [k, $(k).value.trim()]));
  $('save').onclick = () => {
    try {
      const r = L.report('simulation', details(), {plan, summary: trial.summary, trace: trial.trace});
      notice('Download requested for ' + L.download(r) + '. Check Downloads before editing.');
    } catch (e) {
      notice(e.message)
    }
  };
  $('load').onclick = () => $('file').click();
  $('file').onchange = async e => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file) return;
    try {
      if (file.size > 8e6) throw Error('Report exceeds 8 MB');
      const r = JSON.parse(await file.text());
      L.validateReport(r);
      const result = L.replay(r);
      trial = result;
      plan = r.plan;
      history = [];
      corner = null;
      mode = 'stops';
      for (const k of Object.keys(details())) $(k).value = r[k];
      finish();
      notice('Replay matched the saved summary and trace. Use Replay at 5× to watch.');
    } catch (err) {
      notice(err.message)
    }
  };
  reset();
})();
