// 유니버스 뷰: 보드와 같은 지도를 파일 점과 연결선으로 힘 배치해 캔버스에 띄운다. 색은 board.css의 --uni-* 토큰(라이트·다크)을 따른다.
// 무리는 폴더다. 폴더마다 중심 점을 두고 그 폴더 파일을 잇는다. 무리마다 색이 다르고, 점을 끌면 이웃이 따라온다.
// 오른쪽 패널(폰은 아래 시트): 파일 찾기, 고른 점 정보, 무리 목록(켜고 끄기, 개수), 점·선·무리 개수.
// 점을 누르면 보드의 근거 카드를 연다. 여러 지도를 받으면(정적 묶음) 모든 지도를 한 화면에 함께 띄운다(기본)
window.workMapUniverse = function (graph, {open, galaxies = null, jump = null}) {
  const $ = id => document.getElementById(id);
  const root = $('universe'), canvas = root.querySelector('canvas'), ctx = canvas.getContext('2d');
  const panel = root.querySelector('.panel');
  const GROUPS = 12;
  const seeded = seed => () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const placeName = fold => /^[\w.~\-/<>]+$/.test(fold) && !fold.endsWith('/') ? fold + '/' : fold;
  // 테마 토큰은 그릴 때마다 한 번 읽는다(라이트·다크 전환을 따라간다)
  let theme;
  const readTheme = () => {
    const style = getComputedStyle(root), v = name => style.getPropertyValue(name).trim();
    theme = {bg: v('--uni-bg'), label: v('--uni-label'), lit: v('--uni-lit'), focus: v('--uni-focus'), glow: +v('--uni-glow') || 0,
      line: +v('--uni-line') || 0.16, groups: [...Array(GROUPS)].map((_, i) => v('--uni-g' + i)), agent: c => c.startsWith('var(') ? v(c.slice(4, -1)) : c};
  };

  const current = graph.key || 'map';
  const maps = galaxies || [{key: current, title: graph.map.title, map: graph.map}];
  let together = !!galaxies && (window.workMapTogether ?? true);

  // 배치 하나 = 지도 목록의 점·선·무리와 움직임 상태. 같은 목록은 탭을 오가도 같은 배치를 이어 쓴다
  const sims = window.workMapLayouts ||= {};
  function simFor(list) {
    const name = list.map(g => g.key).join('+');
    if (sims[name]) return sims[name];
    const random = seeded(7 + name.length * 131);
    const nodes = [], links = [], groups = new Map(), byKey = {};
    const add = n => { n.x = (random() - 0.5) * 400; n.y = (random() - 0.5) * 400; n.vx = n.vy = 0; n.deg = 0; nodes.push(n); byKey[n.key + ':' + n.id] = n; return n; };
    for (const g of list) {
      for (const [id, , col, , label, about, fold] of g.map.nodes) {
        const gk = g.key + '/' + fold;
        if (!groups.has(gk)) {
          const group = {key: gk, name: placeName(fold), map: g.title, count: 0, color: groups.size % GROUPS, on: true};
          group.hub = add({key: g.key, id: 'folder:' + fold, label: placeName(fold).replace(/^.*\/(?=[^/]+\/$)/, ''), path: placeName(fold), group, hub: true, map: g.title});
          groups.set(gk, group);
        }
        const group = groups.get(gk), [kind, column] = g.map.columns[col];
        const n = add({key: g.key, id, label, about, group, map: g.title,
          column: (kind === 'input' ? 'Input' : kind === 'output' ? 'Output' : 'Stage ' + col) + ' · ' + column});
        group.count++;
        links.push({a: group.hub, b: n, hub: true});
      }
      for (const e of g.map.edges) {
        const [a, b] = e.split(':')[0].split('>').map(id => byKey[g.key + ':' + id]);
        if (a && b && a !== b) { links.push({a, b}); a.deg++; b.deg++; }
      }
    }
    return sims[name] = {nodes, links, groups: [...groups.values()], byKey, random, alpha: 1};
  }
  let sim;
  const build = () => { sim = simFor(together ? maps : maps.filter(g => g.key === current)); };

  // 힘 한 번: 점끼리 밀어냄, 선은 용수철(폴더 선은 짧게), 전체는 가운데로 당김. 끄는 점은 손가락 자리에 고정
  let dragged = null;
  function step() {
    const {nodes, links, random} = sim, alpha = sim.alpha;
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const p = nodes[i], q = nodes[j];
      let dx = q.x - p.x, dy = q.y - p.y, d2 = dx * dx + dy * dy;
      if (d2 < 1) { dx = random() - 0.5; dy = random() - 0.5; d2 = 1; }
      const f = Math.min(900 / d2, 6) * alpha, d = Math.sqrt(d2);
      p.vx -= f * dx / d; p.vy -= f * dy / d; q.vx += f * dx / d; q.vy += f * dy / d;
    }
    for (const {a, b, hub} of links) {
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, f = (d - (hub ? 26 : 55)) * (hub ? 0.08 : 0.03) * alpha;
      a.vx += f * dx / d; a.vy += f * dy / d; b.vx -= f * dx / d; b.vy -= f * dy / d;
    }
    for (const n of nodes) {
      n.vx -= n.x * 0.012 * alpha; n.vy -= n.y * 0.012 * alpha;
      if (n === dragged) { n.vx = n.vy = 0; continue; }
      n.x += n.vx *= 0.6; n.y += n.vy *= 0.6;
    }
    sim.alpha = Math.max(dragged ? 0.3 : 0, sim.alpha * 0.99);
  }
  const moving = () => sim.alpha > 0.015;

  // 보기 변환: 화면 = 세계 * k + (tx, ty). 손대기 전까지는 움직이는 배치를 화면에 계속 맞춘다
  let k = 1, kFit = 1, tx = 0, ty = 0, width = 0, height = 0, autoFit = true;
  const dpr = () => window.devicePixelRatio || 1;
  const shown = n => n.group.on;
  // 넓은 화면은 오른쪽 패널, 폰은 아래 시트가 가린 자리를 뺀다
  function area() {
    const wide = width > 740;
    return {w: width - (wide && !panel.hidden ? panel.offsetWidth : 0), h: height - (wide || panel.hidden ? 0 : panel.offsetHeight)};
  }
  function fit() {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of sim.nodes) if (shown(n)) { x0 = Math.min(x0, n.x); x1 = Math.max(x1, n.x); y0 = Math.min(y0, n.y); y1 = Math.max(y1, n.y); }
    if (!isFinite(x0)) return;
    const pad = 32, {w, h} = area();
    k = kFit = Math.min((w - pad * 2) / Math.max(1, x1 - x0), (h - pad * 2) / Math.max(1, y1 - y0), 3);
    tx = w / 2 - k * (x0 + x1) / 2;
    ty = h / 2 - k * (y0 + y1) / 2;
  }
  const screen = n => ({x: n.x * k + tx, y: n.y * k + ty});
  const sizeOf = n => (n.hub ? 2.6 + Math.sqrt(n.group.count) * 0.7 : 1.6 + Math.sqrt(n.deg) * 0.6) * Math.min(1.8, Math.max(0.8, Math.sqrt(k / kFit)));

  // 고른 점, 올린 점, 찾기 결과, 실시간·재생 자취
  let selected = null, hover = null, query = '', trails = [], touched = new Map(), flights = [], timers = [];
  const keyOf = n => n.key + ':' + n.id;
  const matches = n => !!query && (n.label.toLowerCase().includes(query) || n.group.name.toLowerCase().includes(query));
  const neighbors = focus => {
    const out = new Set();
    if (focus) for (const {a, b} of sim.links) { if (keyOf(a) === focus) out.add(keyOf(b)); if (keyOf(b) === focus) out.add(keyOf(a)); }
    return out;
  };

  let frame = 0;
  const request = () => { if (!frame) frame = requestAnimationFrame(draw); };
  function draw(now = performance.now()) {
    frame = 0;
    const going = moving();
    if (going) { step(); step(); if (autoFit) fit(); }
    readTheme();
    const r = dpr(), color = n => theme.groups[n.group.color];
    ctx.setTransform(r, 0, 0, r, 0, 0);
    ctx.fillStyle = theme.bg;
    ctx.fillRect(0, 0, width, height);
    const focus = hover || selected, near = neighbors(focus);
    const dim = n => (focus && keyOf(n) !== focus && !near.has(keyOf(n))) || (query && !matches(n) && keyOf(n) !== focus);
    // 연결선: 무리 색을 띤 아주 옅은 실선. 고른 점의 선만 또렷하게
    ctx.lineCap = 'round';
    for (const {a, b, hub} of sim.links) {
      if (!shown(a) || !shown(b)) continue;
      const p = screen(a), q = screen(b), lit = focus && (keyOf(a) === focus || keyOf(b) === focus);
      ctx.globalAlpha = lit ? 0.85 : dim(a) && dim(b) ? theme.line / 4 : hub ? theme.line * 1.4 : theme.line;
      ctx.strokeStyle = lit ? theme.lit : color(b);
      ctx.lineWidth = lit ? 1 : 0.6;
      ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(q.x, q.y); ctx.stroke();
    }
    // 재생·실시간 자취: 지나온 길은 그 에이전트 색으로 옅게
    for (const t of trails) {
      ctx.globalAlpha = 0.45;
      ctx.strokeStyle = theme.agent(t.color);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      t.ids.map(here).filter(n => n && shown(n)).forEach((n, i) => { const s = screen(n); i ? ctx.lineTo(s.x, s.y) : ctx.moveTo(s.x, s.y); });
      ctx.stroke();
    }
    // 점: 무리 색(다크는 살짝 번지는 빛). AI가 연 파일은 그 에이전트 색 테두리
    const labels = [], zoomText = Math.min(1, Math.max(0, (k / kFit - 1.6) / 1.2));
    for (const n of sim.nodes) {
      if (!shown(n)) continue;
      const key = keyOf(n), p = screen(n), size = sizeOf(n), ai = touched.get(key), faded = dim(n);
      ctx.globalAlpha = faded ? 0.18 : 1;
      ctx.shadowColor = color(n);
      ctx.shadowBlur = faded ? 0 : theme.glow * (n.hub ? 1.6 : 1);
      ctx.fillStyle = key === focus ? theme.focus : color(n);
      ctx.beginPath(); ctx.arc(p.x, p.y, size, 0, Math.PI * 2); ctx.fill();
      ctx.shadowBlur = 0;
      if (ai) {
        ctx.globalAlpha = ai.now ? 1 : 0.55;
        ctx.strokeStyle = theme.agent(ai.color);
        ctx.lineWidth = ai.now ? 2 : 1.2;
        ctx.beginPath(); ctx.arc(p.x, p.y, size + (ai.now ? 4 : 2.5), 0, Math.PI * 2); ctx.stroke();
      }
      const strong = key === focus || ai?.now || matches(n);
      const alpha = strong ? 1 : near.has(key) ? 0.85 : faded ? 0 : n.hub ? 0.3 + 0.6 * zoomText : 0.8 * zoomText;
      // 화면 밖 점의 이름은 가장자리로 끌어오지 않는다
      if (alpha > 0.02 && p.x > -8 && p.x < width + 8 && p.y > -8 && p.y < height + 8) labels.push({p, size, alpha, strong, text: ai?.now ? n.label + ' · ' + ai.tag : n.label, color: ai?.now ? theme.agent(ai.color) : null});
    }
    ctx.textAlign = 'center';
    for (const l of labels) {
      ctx.globalAlpha = l.alpha;
      ctx.font = (l.strong ? '600 ' : '') + '11px Pretendard Variable, Pretendard, -apple-system, system-ui, sans-serif';
      const half = ctx.measureText(l.text).width / 2, x = Math.min(width - half - 4, Math.max(half + 4, l.p.x));
      ctx.fillStyle = l.color || theme.label;
      ctx.fillText(l.text, x, l.p.y + l.size + 12);
    }
    // 움직이는 점: 앞 점에서 이 점으로 700ms 동안 날아간다
    flights = flights.filter(f => now - f.start < 700);
    for (const f of flights) {
      const a = here(f.from), b = here(f.to);
      if (!a || !b || !shown(a) || !shown(b)) continue;
      const t = Math.max(0, (now - f.start) / 700), p = screen(a), q = screen(b);
      ctx.globalAlpha = 1;
      ctx.fillStyle = theme.agent(f.color);
      ctx.beginPath(); ctx.arc(p.x + (q.x - p.x) * t, p.y + (q.y - p.y) * t, 3.5, 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (flights.length || going) request();
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    width = box.width; height = box.height;
    canvas.width = Math.round(width * dpr()); canvas.height = Math.round(height * dpr());
    if (autoFit) fit();
    request();
  }
  new ResizeObserver(resize).observe(canvas);
  // 테마 리스너는 한 번만 달고, 지금 열린 화면의 그리기를 부른다(탭을 열 때마다 쌓이지 않게)
  window.workMapThemeRedraw = request;
  if (!window.workMapThemeWatch) {
    window.workMapThemeWatch = true;
    matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', () => window.workMapThemeRedraw?.());
  }

  // 손가락·마우스: 점을 끌면 그 점을 옮기고 이웃이 따라온다. 빈 곳을 끌면 화면 이동, 두 손가락은 확대, 짧게 누르면 점 고르기. 휠은 확대
  const pointers = new Map();
  let gesture = null;
  const local = event => { const b = canvas.getBoundingClientRect(); return {x: event.clientX - b.left, y: event.clientY - b.top}; };
  function hit(p) {
    let best = null, dist = 22;
    for (const n of sim.nodes) {
      if (!shown(n)) continue;
      const s = screen(n), d = Math.hypot(s.x - p.x, s.y - p.y);
      if (d < dist) [best, dist] = [n, d];
    }
    return best;
  }
  function zoomAt(p, factor) {
    const next = Math.min(10, Math.max(0.1, k * factor));
    tx = p.x - (p.x - tx) * next / k; ty = p.y - (p.y - ty) * next / k; k = next;
    request();
  }
  canvas.addEventListener('pointerdown', event => {
    autoFit = false;
    canvas.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, local(event));
    const pts = [...pointers.values()];
    if (pts.length === 1) gesture = {start: pts[0], at: performance.now(), tx, ty, moved: 0, node: hit(pts[0])};
    else {
      dragged = null;
      gesture = {pinch: Math.max(1, Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y)), k, mid: {x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2}, tx, ty, moved: 99};
    }
  });
  canvas.addEventListener('pointermove', event => {
    const p = local(event);
    if (!pointers.has(event.pointerId)) {
      const found = hit(p), key = found ? keyOf(found) : null;
      canvas.style.cursor = found ? 'pointer' : 'grab';
      if (key !== hover) { hover = key; info(); request(); }
      return;
    }
    pointers.set(event.pointerId, p);
    const pts = [...pointers.values()];
    if (gesture?.pinch && pts.length >= 2) {
      const d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y), mid = {x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2};
      const next = Math.min(10, Math.max(0.1, gesture.k * d / gesture.pinch));
      tx = mid.x - (gesture.mid.x - gesture.tx) * next / gesture.k;
      ty = mid.y - (gesture.mid.y - gesture.ty) * next / gesture.k;
      k = next;
      request();
    } else if (gesture && !gesture.pinch) {
      gesture.moved = Math.max(gesture.moved, Math.hypot(p.x - gesture.start.x, p.y - gesture.start.y));
      if (gesture.node && gesture.moved >= 6) {
        dragged = gesture.node;
        dragged.x = (p.x - tx) / k; dragged.y = (p.y - ty) / k;
        sim.alpha = Math.max(sim.alpha, 0.3);
      } else if (!gesture.node) {
        tx = gesture.tx + p.x - gesture.start.x; ty = gesture.ty + p.y - gesture.start.y;
      }
      request();
    }
  });
  const release = event => {
    const p = pointers.get(event.pointerId);
    pointers.delete(event.pointerId);
    if (event.type === 'pointerup' && gesture && !gesture.pinch && gesture.moved < 6 && performance.now() - gesture.at < 600 && p) {
      const found = hit(p);
      if (found) choose(found);
      else if (selected) choose(null);
    }
    dragged = null;
    if (pointers.size === 1) gesture = {start: [...pointers.values()][0], at: 0, tx, ty, moved: 99};
    else if (!pointers.size) gesture = null;
    request();
  };
  canvas.addEventListener('pointerup', release);
  canvas.addEventListener('pointercancel', release);
  canvas.addEventListener('pointerleave', () => { if (hover) { hover = null; info(); request(); } });
  canvas.addEventListener('wheel', event => { event.preventDefault(); autoFit = false; zoomAt(local(event), Math.exp(-event.deltaY * 0.0015)); }, {passive: false});

  // 키보드: 화살표로 점을 무리 순서대로 옮기고 Enter로 고른다. +와 -는 확대와 축소. 포인터로 올린 점과 같은 hover를 쓴다
  canvas.addEventListener('keydown', event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const move = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key], zoom = {'+': 1.25, '=': 1.25, '-': 0.8}[event.key];
    const now = sim.byKey[hover || selected];
    if (move) {
      const order = sim.groups.filter(g => g.on).flatMap(g => sim.nodes.filter(n => n.group === g));
      if (!order.length) return;
      const at = order.indexOf(now), n = order[at < 0 ? (move > 0 ? 0 : order.length - 1) : (at + move + order.length) % order.length];
      hover = keyOf(n);
      const p = screen(n), {w, h} = area();
      if (p.x < 24 || p.x > w - 24 || p.y < 24 || p.y > h - 24) { autoFit = false; tx += w / 2 - p.x; ty += h / 2 - p.y; }
      info(n);
      request();
    } else if (zoom) {
      const {w, h} = area();
      autoFit = false;
      zoomAt(now ? screen(now) : {x: w / 2, y: h / 2}, zoom);
    } else if ((event.key === 'Enter' || event.key === ' ') && now && shown(now)) choose(now);
    // 파일 점은 보드의 Escape 처리기가 푼다. 폴더 점과 다른 지도의 점만 여기서 푼다
    else if (event.key === 'Escape' && selected && !ownFile(selected)) { choose(null); event.stopPropagation(); }
    else return;
    event.preventDefault();
  });
  canvas.addEventListener('focus', () => info());
  canvas.addEventListener('blur', () => { hover = null; info(); request(); });

  // 점 고르기: 지금 지도의 파일이면 보드의 근거 카드를 열고 닫는다(보드가 select로 선택을 되돌려 준다).
  // 폴더 점과 다른 지도의 점은 패널 정보만 바꾼다
  const ownFile = key => key?.startsWith(current + ':') && !key.includes(':folder:');
  function choose(n) {
    const key = n && keyOf(n);
    if (ownFile(key) || (!n && ownFile(selected))) return open((key || selected).slice(current.length + 1));
    selected = key && key !== selected ? key : null;
    info();
    request();
  }

  // 패널
  const infoBox = panel.querySelector('.info'), list = panel.querySelector('.groups ul'), all = panel.querySelector('.groups .all');
  const make = (tag, className, text) => Object.assign(document.createElement(tag), className ? {className} : {}, text != null ? {textContent: text} : {});
  let drawn;
  function info(n = selected && sim.byKey[selected]) {
    const keys = !n && canvas.matches(':focus-visible');
    // 같은 내용이면 다시 만들지 않는다. 캔버스가 포커스를 잃을 때 패널 단추를 바꿔치우면 누르던 클릭이 사라진다
    if (drawn && drawn.n === n && drawn.keys === keys) return;
    drawn = {n, keys};
    if (!n) {
      infoBox.replaceChildren(make('p', 'empty', keys ? 'Arrow keys move between dots, Enter opens one, + and - zoom' : 'Select a dot to see it here'));
      return;
    }
    const links = sim.links.filter(l => !l.hub && (l.a === n || l.b === n)).length;
    const rows = [make('strong', null, n.path || n.label),
      make('p', null, n.hub ? `${n.map} · folder · ${n.group.count} files` : `${n.map} · ${n.column} · ${n.group.name}`)];
    if (!n.hub) rows.push(make('p', 'about', n.about), make('p', null, `${links} links`));
    if (!n.hub && n.key !== current && jump) {
      const go = make('button', null, 'See the evidence in this map');
      go.type = 'button';
      go.onclick = () => jump(n.key, n.id);
      rows.push(go);
    }
    infoBox.replaceChildren(...rows);
  }
  function groupsList() {
    list.replaceChildren(...sim.groups.map(g => {
      const item = make('li'), label = make('label'), box = make('input'), dot = make('i');
      box.type = 'checkbox';
      box.checked = g.on;
      box.onchange = () => { g.on = box.checked; dropHidden(); sync(); if (autoFit) fit(); request(); };
      dot.style.background = `var(--uni-g${g.color})`;
      label.append(box, dot, make('span', null, (together ? g.map + ' · ' : '') + g.name), make('small', null, g.count));
      item.append(label);
      return item;
    }));
    sync();
  }
  function sync() {
    const on = sim.groups.filter(g => g.on);
    all.checked = on.length === sim.groups.length;
    all.indeterminate = on.length > 0 && on.length < sim.groups.length;
    panel.querySelector('.stats').textContent =
      `${sim.nodes.filter(shown).length} dots · ${sim.links.filter(l => shown(l.a) && shown(l.b)).length} lines · ${on.length} groups`;
  }
  // 끈 무리의 점을 고르고 있었으면 고름을 푼다
  function dropHidden() {
    const n = selected && sim.byKey[selected];
    if (n && !shown(n)) { selected = null; info(); }
  }
  all.onchange = () => { sim.groups.forEach(g => { g.on = all.checked; }); dropHidden(); groupsList(); request(); };
  const search = panel.querySelector('input[type=search]');
  search.oninput = () => { query = search.value.trim().toLowerCase(); request(); };
  search.onkeydown = event => {
    if (event.key !== 'Enter') return;
    const found = sim.nodes.find(n => shown(n) && matches(n) && n.key === current && !n.hub) || sim.nodes.find(n => shown(n) && matches(n));
    if (found) choose(found);
  };
  const grip = panel.querySelector('.grip');
  grip.onclick = () => { grip.setAttribute('aria-expanded', panel.classList.toggle('open')); if (autoFit) fit(); request(); };
  // 시트가 다 펼쳐지거나 접힌 뒤의 높이로 다시 맞춘다
  panel.addEventListener('transitionend', () => { if (autoFit) { fit(); request(); } });
  const togetherBox = panel.querySelector('.together');
  togetherBox.hidden = !galaxies;
  if (galaxies) togetherBox.querySelector('span').textContent = 'Show ' + galaxies.length + ' maps together';
  togetherBox.querySelector('input').checked = together;
  togetherBox.querySelector('input').onchange = event => {
    together = window.workMapTogether = event.target.checked;
    selected = null;
    build(); autoFit = true; fit(); groupsList(); info(); request();
  };
  root.querySelector('.fit').onclick = () => { autoFit = true; fit(); request(); };

  build();
  groupsList();
  info();
  // 움직임을 줄이는 설정이면 배치를 미리 끝까지 돌려 둔다
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) while (moving()) step();

  const here = id => sim.byKey[current + ':' + id];
  return {
    show() { resize(); request(); },
    // 재생을 되감거나 멈출 때, 실시간 보기를 끌 때 예약된 이동을 지운다
    stop() { timers.forEach(clearTimeout); timers = []; flights = []; request(); },
    select(id) { selected = id ? current + ':' + id : null; info(); request(); },
    // 보드의 실시간·재생 상태를 받는다. agents: 에이전트마다 최근 걸음(지도 점 id), fresh: 새로 온 걸음
    update(agents, fresh) {
      touched = new Map(); trails = [];
      for (const {color, ids, tag} of agents) {
        const seen = ids.filter(here);
        seen.forEach((id, i) => {
          const key = current + ':' + id, now = i === seen.length - 1;
          if (now || !touched.get(key)?.now) touched.set(key, {color, now, tag});
        });
        if (seen.length > 1) trails.push({color, ids: seen});
      }
      if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
        fresh.forEach(({color, from, to}, i) => {
          if (from && here(from) && here(to) && from !== to) timers.push(setTimeout(() => { flights.push({color, from, to, start: performance.now()}); request(); }, i * 750));
        });
      }
      request();
    },
  };
};
