// 선 검사: 보드에 그려진 선의 겹침·엇갈림·글자 위 지나감·뭉침을 센다. 좌표는 모두 화면 기준이다.
// board.js는 칸 건너는 선의 차선 순서를 고를 때, lines.mjs(map.py --check-lines)는 기준 판정에 같은 함수를 쓴다
window.workMapLines = () => {
  const lines = [...document.querySelectorAll('svg.lines:not(.flow) g[data-a][data-b]')].map(g => {
    const path = g.firstElementChild, m = path.getScreenCTM();
    const tokens = path.getAttribute('d').match(/[MLHVQ]|-?(?:\d*\.)?\d+(?:e[-+]?\d+)?/ig);
    const segs = [];
    let cur;
    const screen = p => { const q = new DOMPoint(p.x, p.y).matrixTransform(m); return {x: q.x, y: q.y}; };
    while (tokens.length) {
      const c = tokens.shift(), n = () => Number(tokens.shift());
      let pts;
      if (c === 'Q') {
        const k = {x: n(), y: n()}, q = {x: n(), y: n()}, p = cur;
        pts = Array.from({length: 4}, (_, i) => { const t = (i + 1) / 4, s = 1 - t;
          return {x: s * s * p.x + 2 * s * t * k.x + t * t * q.x, y: s * s * p.y + 2 * s * t * k.y + t * t * q.y}; });
      } else pts = [c === 'H' ? {x: n(), y: cur.y} : c === 'V' ? {x: cur.x, y: n()} : {x: n(), y: n()}];
      for (const q of pts) { if (c !== 'M' && (q.x !== cur.x || q.y !== cur.y)) segs.push([screen(cur), screen(q)]); cur = q; }
    }
    return {a: g.dataset.a, b: g.dataset.b, segs};
  });
  const E = 1e-6, cross = (a, b, c) => (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
  const opp = (u, v) => (u > E && v < -E) || (u < -E && v > E);
  const axis = ([p, q]) => Math.abs(p.y - q.y) < 0.01 ? 'h' : Math.abs(p.x - q.x) < 0.01 ? 'v' : null;
  const span = (s, k) => [Math.min(s[0][k], s[1][k]), Math.max(s[0][k], s[1][k])];
  // 같은 파일에 닿는 두 선(같은 출발·같은 도착 줄기, 들어와서 나가는 선)은 그 파일 앞에서 설계상 붙으므로 겹침·뭉침에서 뺀다
  const shared = (l, r) => [l.a, l.b].some(id => id === r.a || id === r.b);
  const out = {lines: lines.length, overlap: [], crossing: [], clump: [], text: []};
  for (const [i, l] of lines.entries()) for (const r of lines.slice(i + 1)) {
    let over = false, x = false, near = null;
    for (const s of l.segs) for (const t of r.segs) {
      const [a, b] = s, [c, d] = t, u = cross(a, b, c), v = cross(a, b, d), w = cross(c, d, a), z = cross(c, d, b);
      if ([u, v, w, z].every(q => Math.abs(q) < 0.01)) {
        const k = Math.abs(a.x - b.x) > Math.abs(a.y - b.y) ? 'x' : 'y', [p0, p1] = span(s, k), [q0, q1] = span(t, k);
        over ||= Math.min(p1, q1) - Math.max(p0, q0) >= 1;
      } else if (opp(u, v) && opp(w, z)) x = true;
      // 뭉침: 같은 방향 곧은 선이 2.5px보다 가깝게 6px 넘게 나란히 간다(겹침은 따로 센다)
      const ax = axis(s);
      if (ax && ax === axis(t)) {
        const [k, o] = ax === 'h' ? ['x', 'y'] : ['y', 'x'], gap = Math.abs(a[o] - c[o]);
        const [p0, p1] = span(s, k), [q0, q1] = span(t, k);
        if (!near && gap > 0.01 && gap < 2.5 && Math.min(p1, q1) - Math.max(p0, q0) > 6)
          near = `${ax === 'h' ? 'horizontal' : 'vertical'} ${gap.toFixed(1)}px @${Math.round(a.x)},${Math.round(a.y)}`;
      }
    }
    const pair = l.a + '>' + l.b + ' ' + r.a + '>' + r.b;
    if (over && !shared(l, r)) out.overlap.push(pair);
    if (near && !shared(l, r)) out.clump.push(pair + ' · ' + near);
    if (x) out.crossing.push(pair);
  }
  // 글자 위 지나감: 파일 이름·설명, 폴더 이름, 칸 머리 글자의 실제 글자 상자를 선이 지나간다
  const boxes = [];
  for (const el of document.querySelectorAll('.file b, .file .info span, .place, .column h2')) {
    const range = document.createRange();
    range.selectNodeContents(el);
    for (const r of range.getClientRects()) if (r.width > 1) boxes.push({r, name: el.closest('.file')?.dataset.id ?? el.textContent.trim().slice(0, 16)});
  }
  // 선분을 글자 상자(안쪽 1px)로 잘라 남는 길이가 있으면 지나간 것이다(Liang-Barsky)
  const hits = ([p, q], r) => {
    let t0 = 0, t1 = 1;
    const dx = q.x - p.x, dy = q.y - p.y;
    for (const [d, e] of [[-dx, p.x - (r.left + 1)], [dx, r.right - 1 - p.x], [-dy, p.y - (r.top + 1)], [dy, r.bottom - 1 - p.y]]) {
      if (d === 0) { if (e <= 0) return false; continue; }
      const t = e / d;
      if (d < 0) t0 = Math.max(t0, t); else t1 = Math.min(t1, t);
      if (t0 >= t1) return false;
    }
    return true;
  };
  for (const l of lines) {
    const on = [...new Set(boxes.filter(({r}) => l.segs.some(s => hits(s, r))).map(b => b.name))];
    if (on.length) out.text.push(l.a + '>' + l.b + ' ' + on.join('|'));
  }
  out.columns = document.querySelectorAll('#columns .column').length;
  return out;
};
