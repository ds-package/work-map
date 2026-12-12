// 보드 화면: 칸(인풋 → 단계 → 아웃풋) 안에 폴더 묶음과 파일 줄을 세우고 연결을 꺾인 선으로 잇는다. 파일 줄을 올리거나 누르면 그 파일의 선과 이어진 줄만 진하게 남긴다
const $ = id => document.getElementById(id);
const make = (tag, className, text) => Object.assign(document.createElement(tag), className ? {className} : {}, text != null ? {textContent: text} : {});
const icon = (name, size) => Object.assign(make('img'), {src: 'icons/' + name + '.svg', alt: '', width: size, height: size});
const PATHLIKE = /^[\w.~\-/<>]+$/;
// shortcut: 폴더가 아닌 위치는 이름으로 아이콘을 고른다(홈 아래 폴더 · ~기록 · ~출력). 지도 데이터에 위치 종류가 생기면 그 값으로 바꾼다
const placeIcon = fold => fold.startsWith('~') ? 'flower' : /log/i.test(fold) ? 'terminal' : /output/i.test(fold) ? 'anchor' : 'folder';
const placeName = fold => PATHLIKE.test(fold) && !fold.endsWith('/') ? fold + '/' : fold;

// 한 칸의 점을 순서대로 놓고 같은 폴더끼리 처음 나온 자리에 묶는다
function groups(nodes) {
  const out = new Map();
  for (const node of [...nodes].sort((p, q) => p[1] - q[1] || p[3] - q[3])) {
    if (!out.has(node[6])) out.set(node[6], []);
    out.get(node[6]).push(node);
  }
  return [...out];
}

// 화면 문구. 공개판은 publish.py가 public/en.json으로 영어로 바꾼다({이름}은 값으로 바뀐다)
const TEXT = {
  locale: 'en-US', link: 'link', expand: 'Expand {name}', collapse: 'Collapse {name}', readOnly: '{name} (read only)',
  nextStage: 'to the next stage', skipStages: 'skips {n} stages', backStage: 'back to an earlier stage',
  toBoard: 'Change View: switch to board', toUniverse: 'Change View: switch to universe view', fullEnter: 'Full screen', fullExit: 'Exit full screen',
  callers: '← into this item', callees: 'from this item →', noLinks: 'No linked items', evidence: '{name} · evidence',
  noSource: 'No source is linked to this item.', viewSource: 'View source · {where}', loadingSource: 'Loading source…',
  sourceFailed: 'Could not load the source. Select the item again.',
  op_read: 'read', op_edit: 'edit', op_add: 'add', op_del: 'delete', op_cmd: 'run', op_skill: 'skill', op_fail: 'failed',
  outside: 'outside the map · {path}', noAgents: 'No AI is working right now.', disconnected: 'Lost the connection to the map server.', livePaused: 'Live view paused.',
  replayAbout: 'Replay · {agents} sessions at once · {day} {from}–{to} · {count} events on the map',
  replayNote: 'Only times, actions and map files were taken from real session logs. No conversation or command text is included.',
  seekText: '{n} of {total} events', play: 'Play', pause: 'Pause', playAgain: 'Play again', hold: 'Pause', resume: 'Resume',
  livePause: 'Pause live view', liveResume: 'Resume live view',
};

const relationNames = {
  'Code call': 'calls',
  'Code reference': 'reference',
  'Guide reference': 'guide reference',
  'Docs and guides': 'doc reference',
  'File read': 'reads',
  'File write': 'writes',
  'Result return': 'returns',
  'Change send': 'sends changes',
};

function setAvatar(img) {
  const owner = img.dataset.owner;
  if (!owner) return;
  img.addEventListener('error', () => {
    const initial = document.createElement('span');
    initial.className = 'avatar-initial';
    initial.textContent = owner[0].toUpperCase();
    initial.title = owner;
    img.replaceWith(initial);
  }, {once: true});
  img.setAttribute('alt', owner);
  img.setAttribute('src', 'https://github.com/' + owner + '.png?size=36');
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = setAvatar;
} else {
  setAvatar($('avatar'));
  window.workMap.graph.then(renderBoard).catch(() => { $('columns').textContent = 'Could not load the map. Check that the preview server is running, then reload.'; });
}

function renderBoard(graph) {
  const m = graph.map;
  document.title = m.title;
  $('repo').textContent = m.title;
  const copy = graph.copy;
  const say = (key, vars = {}) => TEXT[key].replace(/\{(\w+)\}/g, (_, k) => vars[k]);
  $('about').textContent = $('about').title = copy?.intro ?? m.intro;
  const relations = new Map(graph.nodes.map(step => [step.label, relationNames[step.lane]]));
  const relation = (from, to) => relations.get(from + '>' + to) ?? say('link');
  // calls[a]: a가 부르는·읽는 쪽(불리는 쪽), callers[b]: b를 부르는·읽는 쪽(부르는 쪽)
  const calls = {}, callers = {};
  for (const edge of m.edges) {
    const [a, b] = edge.split(':')[0].split('>');
    (calls[a] ??= new Set()).add(b);
    (callers[b] ??= new Set()).add(a);
  }
  const rows = {};
  const last = m.columns.length - 1;
  $('columns').style.setProperty('--columns', m.columns.length);
  const stageNames = [];
  m.columns.forEach(([, name, desc, detail], col) => {
    const column = make('section', 'column');
    const [heading, summary] = copy?.columns?.[col] ?? [name, desc];
    stageNames.push(heading);
    // 칸 머리: 이름과 펼치기 단추. 펼치면 흰 설명 칸이 칸 내용 위를 덮고 아래 내용은 어둡게 가린다(Figma 2998:4144)
    const head = make('div', 'head');
    const title = make('h2', null, heading + (col < last ? ' →' : ''));
    const fold = make('button', 'fold');
    fold.type = 'button';
    fold.setAttribute('aria-expanded', 'false');
    fold.setAttribute('aria-label', say('expand', {name: heading}));
    fold.append(icon('caret', 12));
    const more = make('p', 'more', copy?.details?.[col] ?? detail ?? summary);
    more.id = 'more-' + col;
    more.hidden = true;
    fold.setAttribute('aria-controls', more.id);
    const toggle = () => {
      const open = more.hidden;
      if (open) document.querySelectorAll('#columns .column.open .fold').forEach(other => other.click());
      more.hidden = !open;
      column.classList.toggle('open', open);
      fold.setAttribute('aria-expanded', open);
      fold.setAttribute('aria-label', say(open ? 'collapse' : 'expand', {name: heading}));
      widen(open ? col : null);
    };
    fold.onclick = toggle;
    head.append(title, fold, more);
    const body = make('div', 'groups');
    // 가림막(.groups::after)을 누르면 접는다
    body.addEventListener('click', event => { if (event.target === body && column.classList.contains('open')) toggle(); });
    for (const [fold, list] of groups(m.nodes.filter(n => n[2] === col))) {
      const group = make('div', 'group');
      const place = make('p', 'place');
      const kindIcon = placeIcon(fold);
      place.append(icon(kindIcon, 16), placeName(fold));
      group.append(place);
      for (const [id, , , , label, about] of list) {
        const row = make('button', 'file');
        row.type = 'button';
        row.dataset.id = id;
        const text = make('span', 'info');
        text.append(make('b', null, label), make('span', null, copy?.descriptions?.[id] ?? about));
        row.append(make('span', 'mark'), text);
        row.firstChild.append(icon(kindIcon === 'terminal' ? 'chats' : 'file', 18));
        if (kindIcon !== 'terminal') row.firstChild.append(Object.assign(icon('file-link', 18), {className: 'on'}));
        rows[id] = row;
        group.append(row);
      }
      body.append(group);
    }
    column.append(head, body);
    $('columns').append(column);
  });

  // 두 칸 이상 거슬러 가는 묶음(출발 파일)마다 위쪽 전용 통로 차선 하나가 들 수 있게 칸 내용 위 여백을 넓힌다(기본 24px, 차선 4px)
  const colOfId = Object.fromEntries(m.nodes.map(n => [n[0], n[2]]));
  const roofs = new Set(m.edges.map(e => e.split(':')[0].split('>')).filter(([a, b]) => colOfId[a] - colOfId[b] >= 2).map(([a]) => a)).size;
  if (roofs) document.querySelectorAll('#columns .groups').forEach(g => { g.style.paddingTop = Math.max(24, 12 + 4 * roofs) + 'px'; });

  // 칸 안 연결선: 파일 아이콘 왼쪽 여백에 꺾인 괄호 선(Figma 2997:2197). 실선은 호출, 점선은 참조
  // 짧은 연결이 안쪽, 겹치는 연결은 3px씩 바깥으로 물러난다. 폴더 묶음을 건너는 선은 묶음 바깥 여백(18px)부터 쓴다
  // 칸을 건너는 연결도 같은 말투로 세로줄 경계 옆 여백을 지나는 꺾인 선이다. 평소엔 연하고, 고른 파일의 선만 진하다
  const SVG = 'http://www.w3.org/2000/svg';
  const lines = [], paths = new Map();
  const edgeList = m.edges.map(e => { const [ab, kind] = e.split(':'); const [a, b] = ab.split('>'); return {a, b, kind}; })
    .filter(e => rows[e.a] && rows[e.b] && e.a !== e.b);
  const isRef = e => /\b(reference|guide|read)/i.test(graph.nodes.find(n => n.label === e.a + '>' + e.b)?.lane || '');
  const colOf = id => rows[id].closest('.column');
  const arrowTo = (x, y, dir) => `M${x - dir * 2.65} ${y - 2.65}L${x} ${y}L${x - dir * 2.65} ${y + 2.65}`;
  // 선 하나 = 선, 화살촉, (칸을 건너면) 출발 점, 올리기 쉽게 넓힌 보이지 않는 판정 영역
  function addLine(svg, e, d, tip, dot) {
    const g = document.createElementNS(SVG, 'g');
    g.setAttribute('class', isRef(e) ? 'ref' : 'call');
    // 출발·도착을 달아 두면 선 검사(겹침·교차 세기)와 디버깅에서 선을 구분할 수 있다
    g.dataset.a = e.a;
    g.dataset.b = e.b;
    const parts = [[d], [tip], ...(dot ? [[`M${dot.x - 1.5} ${dot.y}a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0 -3 0`, 'dot']] : []), [d, 'hit']];
    for (const [part, name] of parts) {
      const path = document.createElementNS(SVG, 'path');
      path.setAttribute('d', part);
      if (name) path.setAttribute('class', name);
      g.append(path);
    }
    const line = {path: g, a: e.a, b: e.b};
    g.lastChild.addEventListener('pointerenter', event => showLine(line, event));
    g.lastChild.addEventListener('pointermove', moveTip);
    g.lastChild.addEventListener('pointerleave', hideLine);
    svg.append(g);
    lines.push(line);
    paths.set(e.a + '>' + e.b, g.firstChild);
  }
  // 선에 올리면 그 선만 진하게 하고, 옆 말풍선에 연결 종류 · 출발 → 도착 · 단계 이동을 한 줄로 보인다
  const READ_ONLY = new Set(['reference', 'guide reference', 'doc reference']);
  const kindOf = (a, b) => { const name = relation(a, b); return READ_ONLY.has(name) ? say('readOnly', {name}) : name; };
  const stageOf = id => [...document.querySelectorAll('#columns .column')].indexOf(colOf(id));
  const stageMove = (a, b) => {
    const i = stageOf(a), j = stageOf(b);
    return i === j ? '' : j === i + 1 ? say('nextStage') : j > i ? say('skipStages', {n: j - i - 1}) : say('backStage');
  };
  function showLine(line, event) {
    $('columns').classList.add('focus');
    for (const other of lines) other.path.classList.toggle('lit', other === line);
    for (const [key, row] of Object.entries(rows)) row.classList.toggle('lit', key === line.a || key === line.b);
    $('tip').textContent = [kindOf(line.a, line.b), nameOf(line.a) + ' → ' + nameOf(line.b), stageMove(line.a, line.b)].filter(Boolean).join(' · ');
    $('tip').hidden = false;
    moveTip(event);
  }
  function moveTip(event) {
    const tip = $('tip'), x = Math.min(event.clientX + 12, innerWidth - tip.offsetWidth - 8);
    tip.style.left = Math.max(8, x) + 'px';
    tip.style.top = event.clientY + 14 + 'px';
  }
  function hideLine() {
    $('tip').hidden = true;
    light(pinned);
  }
  // 보드 전체(스크롤 내용) 기준 좌표. 절대 위치 svg의 원점은 테두리 안쪽이라 clientTop을 뺀다
  const frame = () => {
    const c = $('columns'), box = c.getBoundingClientRect();
    const x = box.left + c.clientLeft - c.scrollLeft, y = box.top + c.clientTop - c.scrollTop;
    return r => ({left: r.left - x, right: r.right - x, top: r.top - y, bottom: r.bottom - y});
  };
  function spotOf(id, at) {
    const icon = at(rows[id].querySelector('.mark img').getBoundingClientRect());
    return {x: icon.left - 1, y: (icon.top + icon.bottom) / 2, end: at(rows[id].getBoundingClientRect()).right - 6};
  }
  // 펼친 칸은 보드 너비의 50%(폰은 화면 너비), 나머지 칸은 남은 너비를 나눈다. 너비가 바뀌면 선을 다시 그린다
  function widen(col) {
    const box = $('columns'), phone = matchMedia('(max-width: 740px)').matches;
    box.style.gridTemplateColumns = col == null ? '' : m.columns.map((_, i) => i === col ? (phone ? '100%' : '50%') : phone ? 'minmax(260px,85vw)' : 'minmax(0,1fr)').join(' ');
    if (col != null && phone) box.querySelectorAll('.column')[col].scrollIntoView({inline: 'start', block: 'nearest'});
    requestAnimationFrame(() => drawLines());
  }
  function drawLines(search = true) {
    lines.length = 0;
    paths.clear();
    for (const body of document.querySelectorAll('#columns .groups')) {
      body.querySelector(':scope > svg')?.remove();
      const box = body.getBoundingClientRect();
      const svg = document.createElementNS(SVG, 'svg');
      svg.setAttribute('class', 'lines');
      svg.setAttribute('aria-hidden', 'true');
      const here = new Set([...body.querySelectorAll('.file')].map(row => row.dataset.id));
      const spot = id => {
        const r = rows[id].querySelector('.mark img').getBoundingClientRect();
        return {x: r.left - box.left - 1, y: r.top - box.top + r.height / 2, group: rows[id].parentElement};
      };
      const edges = edgeList.filter(e => here.has(e.a) && here.has(e.b))
        .map(e => ({...e, from: spot(e.a), to: spot(e.b)}))
        .sort((p, q) => Math.abs(p.to.y - p.from.y) - Math.abs(q.to.y - q.from.y));
      const taken = [];
      for (const e of edges) {
        const cross = e.from.group !== e.to.group;
        const top = Math.min(e.from.y, e.to.y), bottom = Math.max(e.from.y, e.to.y);
        let lane = 0;
        while ((taken[lane] ||= []).some(([t, b, c]) => c === cross && t < bottom + 4 && top < b + 4)) lane++;
        taken[lane].push([top, bottom, cross]);
        const w = (cross ? 18 : 7) + 3 * lane, right = e.to.x, left = right - w, r = w > 8 ? 2 : 1;
        const y1 = e.from.y + (e.to.y > e.from.y ? 1 - 3 * lane : -1 + 3 * lane), y2 = e.to.y, s = Math.sign(y2 - y1);
        addLine(svg, e, `M${right} ${y1}H${left + r}Q${left} ${y1} ${left} ${y1 + s * r}V${y2 - s * r}Q${left} ${y2} ${left + r} ${y2}H${right}`,
          arrowTo(right, y2, 1));
      }
      body.prepend(svg);
    }
    drawCross(search);
    light(pinned);
    live.redraw();
  }
  // 칸을 건너는 선(Figma 2998:3807): 출발 파일 이름 바로 오른쪽 작은 점에서 나와 같은 높이로 곧게 가로질러 도착 아이콘 앞 화살촉으로 끝난다.
  // 높이가 다르면 출발 칸의 오른쪽 경계 옆 틈에서 꺾어 도착 높이로 간다. 거슬러 가는 선은 출발 칸 왼쪽 틈에서 꺾어 도착 줄 끝으로 들어간다.
  // 같은 출발 파일의 선은 한 틈 자리(줄기)를 나눠 쓰다가 갈라지고, 겹치는 줄기는 3px씩 비켜 선다
  const bend = list => {
    const pts = list.filter((q, i) => !i || q.x !== list[i - 1].x || q.y !== list[i - 1].y);
    const unit = (a, b) => { const d = Math.hypot(b.x - a.x, b.y - a.y) || 1; return {x: (b.x - a.x) / d, y: (b.y - a.y) / d, d}; };
    return pts.map((q, i) => {
      if (!i) return `M${q.x} ${q.y}`;
      if (i === pts.length - 1) return `L${q.x} ${q.y}`;
      const u = unit(pts[i - 1], q), v = unit(q, pts[i + 1]), r = Math.min(2, u.d / 2, v.d / 2);
      return `L${q.x - u.x * r} ${q.y - u.y * r}Q${q.x} ${q.y} ${q.x + v.x * r} ${q.y + v.y * r}`;
    }).join('');
  };
  function drawCross(search = true) {
    $('cross')?.remove();
    const at = frame();
    const colEls = [...document.querySelectorAll('#columns .column')], cols = colEls.map(el => at(el.getBoundingClientRect()));
    const nameEnd = id => {
      const range = document.createRange();
      range.selectNodeContents(rows[id].querySelector('b').firstChild);
      const r = at(range.getBoundingClientRect());
      return {x: r.right + 4, y: (r.top + r.bottom) / 2};
    };
    const GAP = 5, NEAR = 3;
    // 앞으로 가는 선은 칸의 오른쪽 틈, 거슬러 가는 선은 칸의 왼쪽 틈에서만 꺾는다. 그래서 두 방향 선이 같은 틈에 섞이지 않는다
    const laneX = (c, forward, k) => forward ? cols[c].right - 6 - GAP * k : cols[c].left + 6 + GAP * k;
    // 이미 그은 곧은 조각. 새 차선(세로)과 통로(가로)는 같은 파일에 닿지 않는 조각과 3px 안으로 나란히 서지 않는다(선 검사의 뭉침·겹침)
    // 칸 안 괄호 선의 세로줄도 미리 넣어 둔다
    const brackets = [...document.querySelectorAll('#columns .groups > svg g')].map(g => {
      const r = at(g.firstChild.getBoundingClientRect());
      return {at: r.left, lo: r.top, hi: r.bottom, ids: [g.dataset.a, g.dataset.b]};
    });
    let vertical, horizontal;
    const busy = (list, at, lo, hi, ids) => list.some(s => Math.abs(s.at - at) < NEAR && s.lo < hi + 2 && lo < s.hi + 2 && !s.ids.some(id => ids.includes(id)));
    // 칸 c 틈의 차선: 같은 출발(또는 같은 도착) 줄기는 같은 차선을 함께 쓰고, 다른 선과는 겹치거나 붙지 않는 가장 바깥 차선을 쓴다
    let trunks;
    const lane = (c, forward, lo, hi, owner, ids) => {
      const key = c + (forward ? 'R' : 'L');
      for (let k = 0; ; k++) {
        const x = laneX(c, forward, k), used = trunks[key + k] ||= [];
        if (used.some(([t, u, o]) => o !== owner && t < hi + 6 && lo < u + 6) || busy(vertical, x, lo, hi, ids)) continue;
        used.push([lo, hi, owner]);
        return x;
      }
    };
    // 사이에 낀 칸들의 글자 띠(파일 줄과 폴더 이름). 그 칸들을 지날 높이는 띠 사이 빈 틈의 가운데 가까이에서 다른 가로 조각과 붙지 않는 곳을 쓴다
    const bands = c => [...colEls[c].querySelectorAll('.file, .place')].map(row => {
      const r = at(row.getBoundingClientRect()), pad = row.classList.contains('file') ? 6 : 0;
      return [r.top + pad, r.bottom - pad];
    });
    const passY = (between, want, x1, x2, ids) => {
      const blocked = between.flatMap(bands).sort((p, q) => p[0] - q[0]);
      const [lo, hi] = [Math.min(x1, x2), Math.max(x1, x2)];
      if (!blocked.some(([t, u]) => t < want && want < u) && !busy(horizontal, want, lo, hi, ids)) return want;
      const gaps = [];
      let top = -Infinity;
      for (const [t, u] of blocked) { if (t > top) gaps.push([top, t]); top = Math.max(top, u); }
      gaps.push([top, Infinity]);
      const near = ([t, u]) => want < t ? t - want : want > u ? want - u : 0;
      for (const [t, u] of gaps.sort((p, q) => near(p) - near(q))) {
        const mid = isFinite(t) && isFinite(u) ? (t + u) / 2 : isFinite(t) ? t + 8 : u - 8;
        const room = isFinite(t) && isFinite(u) ? Math.max(0, (u - t) / 2 - 2) : 40;
        for (let k = 0; Math.ceil(k / 2) * 4 <= room; k++) {
          const y = mid + (k % 2 ? -1 : 1) * Math.ceil(k / 2) * 4;
          if (!busy(horizontal, y, lo, hi, ids)) return y;
        }
      }
      return want;
    };
    // 위쪽 전용 통로: 칸 머리 아래 여백(.groups 위 안쪽 여백)에 4px 간격 차선. x 범위가 겹치지 않는 선끼리는 같은 차선을 쓴다
    // 아래쪽 전용 통로: 가장 긴 칸의 마지막 파일 줄 아래 8px부터 4px 간격 차선
    const roofTop = at(colEls[0].querySelector('.groups').getBoundingClientRect()).top + 4;
    const floorTop = Math.max(...[...document.querySelectorAll('#columns .file')].map(row => at(row.getBoundingClientRect()).bottom)) + 8;
    const railY = (top, lo, hi, ids) => { for (let k = 0; ; k++) if (!busy(horizontal, top + 4 * k, lo, hi, ids)) return top + 4 * k; };
    const record = (points, ids) => points.slice(1).forEach((q, i) => {
      const p = points[i];
      if (p.y === q.y) horizontal.push({at: p.y, lo: Math.min(p.x, q.x), hi: Math.max(p.x, q.x), ids});
      else if (p.x === q.x) vertical.push({at: p.x, lo: Math.min(p.y, q.y), hi: Math.max(p.y, q.y), ids});
    });
    const bundles = new Map();
    for (const e of edgeList) {
      const ci = stageOf(e.a), cj = stageOf(e.b);
      if (ci === cj) continue;
      const forward = cj > ci, key = e.a + (forward ? '>' : '<');
      const bundle = bundles.get(key) ?? {forward, ci, from: spotOf(e.a, at), start: forward ? nameEnd(e.a) : null, list: [], mode: crossModes.get(key) ?? 'pass'};
      bundle.list.push({e, to: spotOf(e.b, at)});
      bundles.set(key, bundle);
    }
    // 묶음을 차선에 앉히는 순서 하나로 칸 건너는 선을 모두 그린다. 먼저 앉은 묶음이 칸 경계에 가까운 차선을 얻는다
    const render = sequence => {
      trunks = {};
      vertical = brackets.map(b => ({...b}));
      horizontal = [];
      const svg = document.createElementNS(SVG, 'svg');
      svg.id = 'cross';
      svg.setAttribute('class', 'lines cross');
      svg.setAttribute('aria-hidden', 'true');
      for (const b of sequence) {
        b.rail = null;
        const dir = b.forward ? 1 : -1;
        // 거슬러 가는 선은 아이콘 가운데보다 4px 아래에서 떠나고 도착해, 같은 높이로 들어오는 앞으로 가는 선과 겹치지 않는다
        const start = b.forward ? b.start : {x: b.from.x - 3, y: b.from.y + 4};
        const ys = [start.y, ...b.list.map(t => t.to.y)];
        // 여러 칸을 건너는 선은 출발이 같은 것끼리 한 줄기, 바로 옆 칸으로 가는 선은 도착이 같은 것끼리 한 줄기를 쓰고 끝에서 갈라진다
        let gx;
        for (const t of b.list) {
          const ids = [t.e.a, t.e.b];
          const end = b.forward ? {x: t.to.x, y: t.to.y} : {x: t.to.end, y: t.to.y + 4};
          const cj = stageOf(t.e.b), lo = Math.min(b.ci, cj), between = cols.slice(lo + 1, Math.max(b.ci, cj)).map((_, i) => lo + 1 + i);
          // 도착 칸 바로 앞 칸의 틈(앞으로 가면 오른쪽, 거슬러 가면 왼쪽)에서 내려와 도착한다. 같은 도착이면 같은 줄기를 쓴다
          const near = b.forward ? cj - 1 : cj + 1;
          // 두 칸 이상 거슬러 가는 선은 사이 칸을 가로지르지 않고 보드 위쪽 전용 통로(roof)로 돌아간다
          const roof = !b.forward && between.length && b.mode !== 'pass';
          const pass = roof ? null : between.length ? passY(between, end.y, start.x, end.x, ids) : end.y;
          // 이름 줄 가운데와 아이콘 가운데는 1~2px 다르므로 그 정도면 곧은 선으로 본다
          const straight = pass === end.y && Math.abs(end.y - start.y) <= 3;
          const from = straight ? {x: start.x, y: end.y} : start;
          let points;
          if (straight) points = [from, end];
          else if (roof) {
            b.rail ??= railY(b.mode === 'roof' ? roofTop : floorTop, Math.min(...b.list.map(u => cols[stageOf(u.e.b) + 1].left)), start.x, [t.e.a]);
            gx ??= lane(b.ci, false, Math.min(b.rail, ...ys), Math.max(b.rail, ...ys), 'from:' + t.e.a, [t.e.a]);
            const x = lane(near, false, Math.min(b.rail, end.y), Math.max(b.rail, end.y), 'to:' + t.e.b, ids);
            points = [from, {x: gx, y: from.y}, {x: gx, y: b.rail}, {x, y: b.rail}, {x, y: end.y}, end];
          }
          else if (pass === end.y) {
            const x = lane(b.ci, b.forward, Math.min(from.y, end.y), Math.max(from.y, end.y), 'to:' + t.e.b, ids);
            points = [from, {x, y: from.y}, {x, y: end.y}, end];
          } else {
            gx ??= lane(b.ci, b.forward, Math.min(...ys, pass), Math.max(...ys, pass), 'from:' + t.e.a, [t.e.a]);
            const x = lane(near, b.forward, Math.min(pass, end.y), Math.max(pass, end.y), 'to:' + t.e.b, ids);
            points = [from, {x: gx, y: from.y}, {x: gx, y: pass}, {x, y: pass}, {x, y: end.y}, end];
          }
          record(points, ids);
          addLine(svg, t.e, straight ? `M${from.x} ${from.y}H${end.x}` : bend(points), arrowTo(end.x, end.y, dir), from);
        }
      }
      $('columns').prepend(svg);
    };
    // 앉히는 순서에 따라 엇갈림과 뭉침이 달라진다. 순서를 바꿔 그려 보고 linecheck.js로 세어 가장 나은 것을 남긴다.
    // 겹침·글자 위 지나감·뭉침 하나는 엇갈림 1000개보다 나쁘게 친다. 같은 지도는 늘 같은 결과가 나오도록 난수 씨앗을 고정한다
    const inside = lines.length;
    const score = () => { const r = window.workMapLines(); return (r.overlap.length + r.text.length + r.clump.length) * 1000 + r.crossing.length; };
    const attempt = sequence => { lines.length = inside; $('cross')?.remove(); render(sequence); return score(); };
    // 출발점: 지난번에 고른 순서, 없으면 내려가는 묶음은 위에서 출발한 것부터, 올라가는 묶음은 아래에서 출발한 것부터
    const order = b => (b.list[0].to.y > b.from.y ? 1 : -1) * b.from.y;
    const keyOf = new Map([...bundles].map(([k, b]) => [b, k]));
    let best = [...bundles.values()].sort((p, q) => (crossOrder.indexOf(keyOf.get(p)) - crossOrder.indexOf(keyOf.get(q))) || order(p) - order(q));
    // 선 검사(lines.mjs)는 순서를 고른 뒤의 그림을 재도록 이 표시를 기다린다
    const done = () => { document.documentElement.dataset.lines = 'chosen'; };
    if (!window.workMapLines || best.length < 2) return void (render(best), done());
    if (!search) return void render(best);
    let low = attempt(best), seed = 1;
    const far = best.filter(b => !b.forward && b.list.some(t => b.ci - stageOf(t.e.b) >= 2));
    // 두 칸 이상 거슬러 가는 묶음은 사이 칸을 지나는 길(pass), 위쪽 통로(roof), 아래쪽 통로(floor) 중 나은 길을 고른다.
    // 앉힘 순서와 서로 영향을 주므로 순서 고르기 앞뒤로 한 번씩 돈다
    const chooseModes = () => {
      for (let round = 0, better = true; round < 2 && better && low > 0; round++) {
        better = false;
        for (const b of far) {
          const was = b.mode;
          for (const mode of ['pass', 'roof', 'floor']) {
            if (mode === was) continue;
            b.mode = mode;
            const now = attempt(best);
            if (now < low) [low, better] = [now, true]; else b.mode = was;
            if (b.mode === mode) break;
          }
        }
      }
    };
    chooseModes();
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    for (let i = 0; i < 24 && low > 0; i++) {
      const next = [...best];
      for (let k = next.length - 1; k > 0; k--) { const j = Math.floor(random() * (k + 1)); [next[k], next[j]] = [next[j], next[k]]; }
      const now = attempt(next);
      if (now < low) [best, low] = [next, now];
    }
    // 이어서 이웃한 두 묶음의 순서를 바꿔 나아지면 남긴다
    for (let pass = 0, better = true; pass < 3 && better && low > 0; pass++) {
      better = false;
      for (let k = 0; k + 1 < best.length; k++) {
        const next = [...best];
        [next[k], next[k + 1]] = [next[k + 1], next[k]];
        const now = attempt(next);
        if (now < low) [best, low, better] = [next, now, true];
      }
    }
    chooseModes();
    crossOrder = best.map(b => keyOf.get(b));
    crossModes = new Map(far.map(b => [keyOf.get(b), b.mode]));
    attempt(best);
    done();
  }
  // 고른 앉힘 순서. 창 크기를 바꾸는 동안에는 이 순서로 바로 그리고, 멈추면 다시 고른다
  let crossOrder = [], crossModes = new Map();

  let pinned = null;
  // 유니버스 뷰(universe.js): 같은 지도를 힘 배치 점·선으로 띄운다. 점을 누르면 이 보드의 근거 카드를 연다
  const all = window.workMap.all;
  const uni = window.workMapUniverse && $('universe') ? window.workMapUniverse(graph, {
    open: id => rows[id]?.click(),
    galaxies: all?.length > 1 ? all : null,
    jump: window.workMap.go,
  }) : null;
  function setView(view) {
    if (!uni) view = 'board';
    $('columns').hidden = view !== 'board';
    if ($('universe')) $('universe').hidden = view !== 'universe';
    $('view')?.setAttribute('aria-label', say(view === 'universe' ? 'toBoard' : 'toUniverse'));
    window.workMapView = view;
    try { localStorage.setItem('workMapView', view); } catch {}
    if (view === 'universe') uni.show();
  }
  // 전체 화면: 보드와 유니버스 모두. Fullscreen API가 되면 쓰고, 안 되는 곳(iOS Safari)은 머리·탭을 숨긴 꽉 찬 화면으로 대신한다
  const fullOn = () => document.documentElement.classList.contains('full');
  const setFull = on => {
    document.documentElement.classList.toggle('full', on);
    if (on && !document.fullscreenElement) document.documentElement.requestFullscreen?.().catch(() => {});
    if (!on && document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
    $('full').setAttribute('aria-pressed', on);
    $('full').setAttribute('aria-label', say(on ? 'fullExit' : 'fullEnter'));
  };
  if ($('full')) {
    $('full').onclick = () => setFull(!fullOn());
    setFull(fullOn());
    if (!window.workMapFullWatch) {
      window.workMapFullWatch = true;
      // Esc로 브라우저 전체 화면을 나가면 꽉 찬 화면도 함께 푼다
      // 진입이 끝나기 전에 다시 눌러 끈 경우에는 늦게 들어온 브라우저 전체 화면을 바로 나간다
      document.addEventListener('fullscreenchange', () => {
        if (!document.fullscreenElement && fullOn()) $('full')?.click();
        else if (document.fullscreenElement && !fullOn()) document.exitFullscreen?.().catch(() => {});
      });
    }
  }
  if ($('view')) {
    $('view').hidden = !uni;
    $('view').onclick = () => setView(window.workMapView === 'universe' ? 'board' : 'universe');
    let saved = window.workMapView;
    try { saved ??= localStorage.getItem('workMapView'); } catch {}
    setView(saved === 'universe' ? 'universe' : 'board');
  }
  // 파일에 올리거나 누르면 선에 올렸을 때처럼 그 파일과 이어진 선만 진하게, 이어진 파일은 또렷하게, 나머지는 흐리게 한다.
  // 관계 종류와 방향은 선의 화살촉, 선 말풍선, 근거 카드에서만 보인다
  function light(id) {
    $('columns').classList.toggle('focus', !!id);
    for (const line of lines) {
      line.path.classList.toggle('lit', !!id && (line.a === id || line.b === id));
      line.path.classList.toggle('out', !!id && line.a === id);
    }
    for (const [key, row] of Object.entries(rows)) {
      row.classList.toggle('source', key === id);
      row.classList.toggle('lit', !!id && (key === id || !!calls[id]?.has(key) || !!callers[id]?.has(key)));
    }
  }
  const nameOf = id => rows[id].querySelector('b').textContent;
  function proof(id) {
    const [title, side, link, pre] = $('proof').children;
    $('proof').hidden = false;
    side.replaceChildren(...[['caller', say('callers'), callers[id]], ['callee', say('callees'), calls[id]]].map(([kind, head, set]) => {
      const part = make('div', kind);
      part.append(make('b', null, head));
      if (!set?.size) part.append(make('span', null, say('noLinks')));
      for (const other of set || []) {
        const incoming = kind === 'caller';
        const move = incoming ? stageMove(other, id) : stageMove(id, other);
        const type = (incoming ? '← ' + relation(other, id) : relation(id, other) + ' →') + (move ? ' · ' + move : '');
        const go = make('button', null, nameOf(other) + ' · ' + type);
        go.type = 'button';
        go.onclick = () => rows[other].click();
        part.append(go);
      }
      return part;
    }));
    // 근거 줄 하나: 점 자신의 근거, 없으면 이 점에서 나가는 첫 관계, 그것도 없으면 들어오는 첫 관계(map.py file_owners와 같은 순서)
    const index = [n => n.label === id, n => n.label.startsWith(id + '>'), n => n.label.endsWith('>' + id)]
      .map(test => graph.nodes.findIndex(test)).find(i => i >= 0) ?? -1;
    title.textContent = say('evidence', {name: nameOf(id)});
    link.hidden = index < 0;
    if (index < 0) {
      pre.textContent = say('noSource');
      return;
    }
    const step = graph.nodes[index];
    link.textContent = say('viewSource', {where: step.file + ':' + step.line});
    link.href = 'evidence/' + index;
    pre.textContent = say('loadingSource');
    fetch('evidence/' + index).then(r => { if (!r.ok) throw Error(); return r.text(); })
      .then(text => { if (pinned === id) pre.textContent = text.split('\n').slice(3).join('\n'); })
      .catch(() => { if (pinned === id) pre.textContent = say('sourceFailed'); });
  }
  for (const [id, row] of Object.entries(rows)) {
    const enter = () => light(id), leave = () => light(pinned);
    row.addEventListener('pointerenter', enter);
    row.addEventListener('pointerleave', leave);
    row.addEventListener('focus', enter);
    row.addEventListener('blur', leave);
    row.addEventListener('click', () => {
      pinned = pinned === id ? null : id;
      Object.values(rows).forEach(r => r.setAttribute('aria-pressed', r === rows[pinned]));
      light(pinned);
      uni?.select(pinned);
      if (pinned) proof(pinned); else $('proof').hidden = true;
      uncover();
    });
  }
  // 근거 카드가 덮는 높이만큼 칸 아래에 자리를 두어 가려진 줄까지 올려 볼 수 있게 하고, 고른 줄이 가려지면 카드 위로 올린다
  // 카드 자리는 떠오르는 움직임 중에도 흔들리지 않는 offset 값으로 잰다
  const board = $('columns'), card = $('proof');
  const uncover = () => {
    if (!board.isConnected || board.hidden) return;
    board.style.setProperty('--proof-room', card.hidden ? '0px' : board.getBoundingClientRect().bottom - card.offsetTop + 8 + 'px');
    if (!pinned || card.hidden) return;
    const row = rows[pinned].getBoundingClientRect();
    if (row.right <= card.offsetLeft || row.left >= card.offsetLeft + card.offsetWidth || row.bottom <= card.offsetTop) return;
    const head = rows[pinned].closest('.column').querySelector('.head').getBoundingClientRect();
    board.scrollTop += Math.min(row.bottom - card.offsetTop + 8, Math.max(0, row.top - head.bottom));
  };
  // 카드 크기가 바뀔 때와, 유니버스에서 보드로 돌아오거나 창 크기가 바뀔 때 다시 잰다
  const resized = new ResizeObserver(uncover);
  resized.observe(card);
  resized.observe(board);
  // 정적 묶음은 탭마다 보드를 새로 그리므로 문서 리스너는 한 번만 달고, 지금 보드의 처리기만 부른다
  window.workMapEscape = () => { if (pinned) rows[pinned].click(); else if (document.documentElement.classList.contains('full')) $('full')?.click(); };
  if (!window.workMapKeys) {
    window.workMapKeys = true;
    document.addEventListener('keydown', event => { if (event.key === 'Escape') window.workMapEscape?.(); });
  }
  // 함께 보기에서 다른 지도의 점을 누르면: 그 지도로 바꾼 뒤 이 점의 근거 카드를 연다
  if (window.workMapPending) { rows[window.workMapPending]?.click(); window.workMapPending = null; }

  // 실시간 흐름: AI가 파일을 만지면 그 줄이 켜지고, 앞 파일에서 이 파일로 점이 선을 따라 움직인다. 최근 몇 걸음은 연한 자취로 남는다
  // 화면에는 파일 위치·동작·에이전트 이름·시각만 쓴다. 대화 원문은 서버가 애초에 보내지 않는다
  const files = graph.files || [];
  const pause = $('pause');
  const OPS = Object.fromEntries(['read', 'edit', 'add', 'del', 'cmd', 'skill', 'fail'].map(op => [op, say('op_' + op)]));
  const TRAIL = 4, COLORS = 5;
  const live = (() => {
    let state = new Map(), lastSeq = null, frozen = false, timers = [];
    const flow = document.createElementNS(SVG, 'svg'), trails = document.createElementNS(SVG, 'g'), dots = document.createElementNS(SVG, 'g');
    flow.id = 'flow';
    flow.setAttribute('class', 'lines flow');
    flow.setAttribute('aria-hidden', 'true');
    flow.append(trails, dots);
    // 에이전트 색은 처음 나온 순서대로 준다. 동시에 움직이는 다섯까지는 서로 겹치지 않는다
    const palette = new Map();
    const colorOf = who => palette.get(who) ?? palette.set(who, `var(--agent-${palette.size % COLORS})`).get(who);
    const agentName = m => (m.agent === 'codex' ? 'Codex' : 'Claude') + ' ' + m.who;
    const idOf = m => m.node != null ? files[m.node]?.id : null;
    // 움직임이 가리키는 자리: 지도 파일 줄, 지도 밖 파일이면 같은 폴더 묶음 이름, 둘 다 아니면 없음
    const placeOf = m => rows[idOf(m)] || (m.near != null ? rows[files[m.near]?.id]?.parentElement.querySelector('.place') : null);
    const pointOf = (el, at) => { const r = at(el.querySelector('img').getBoundingClientRect()); return {x: (r.left + r.right) / 2, y: (r.top + r.bottom) / 2}; };
    const placed = steps => steps.filter(placeOf);
    // 앞 자리에서 이 자리로 가는 길: 둘을 잇는 지도 선이 있으면 그 선을, 없으면 꺾인 직선을 따른다
    function route(a, b) {
      const at = frame(), to = pointOf(placeOf(b), at);
      if (!a) return [to];
      const from = pointOf(placeOf(a), at), ia = idOf(a), ib = idOf(b);
      const line = paths.get(ia + '>' + ib) || paths.get(ib + '>' + ia);
      if (line && ia !== ib) {
        const length = line.getTotalLength(), matrix = line.getScreenCTM(), out = [];
        for (let i = 0; i <= 40; i++) {
          const p = line.getPointAtLength(length * i / 40).matrixTransform(matrix), q = at({left: p.x, right: p.x, top: p.y, bottom: p.y});
          out.push({x: q.left, y: q.top});
        }
        if (paths.get(ia + '>' + ib) !== line) out.reverse();
        return [from, ...out, to];
      }
      return [from, {x: from.x, y: to.y}, to].flatMap((p, i, all) => i ? [...Array(20)].map((_, k) =>
        ({x: all[i - 1].x + (p.x - all[i - 1].x) * (k + 1) / 20, y: all[i - 1].y + (p.y - all[i - 1].y) * (k + 1) / 20})) : [p]);
    }
    function travel(color, points) {
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      const dot = document.createElementNS(SVG, 'circle');
      dot.setAttribute('r', 3.5);
      dot.style.fill = color;
      dots.append(dot);
      const start = performance.now(), T = 700;
      const step = now => {
        const t = Math.min(1, (now - start) / T), p = points[Math.round(t * (points.length - 1))];
        if (frozen) return dot.remove();
        dot.setAttribute('cx', p.x);
        dot.setAttribute('cy', p.y);
        if (t < 1) requestAnimationFrame(step); else setTimeout(() => dot.remove(), 400);
      };
      requestAnimationFrame(step);
    }
    function redraw() {
      $('columns').append(flow);
      trails.replaceChildren();
      document.querySelectorAll('#columns .ai').forEach(mark => mark.remove());
      // 바뀐 줄만 클래스를 바꿔야 켜지는 반짝임이 2초마다 되풀이되지 않는다
      const want = new Map();
      for (const [who, steps] of state) {
        const color = colorOf(who), seen = placed(steps).slice(-(TRAIL + 1)), now = seen.at(-1);
        for (const m of seen) want.set(placeOf(m), {color, now: m === now});
        // 이름표는 테두리 위에 겹쳐 놓아 줄 높이를 바꾸지 않는다(바뀌면 선 위치가 어긋난다)
        if (now) {
          const here = placeOf(now), mark = make('span', 'ai'), dot = make('i');
          dot.title = agentName(now) + ' · ' + OPS[now.op] + (now.outside ? ' · ' + now.outside : '');
          dot.setAttribute('role', 'img');
          dot.setAttribute('aria-label', dot.title);
          dot.style.setProperty('--agent', color);
          if (now.agent !== 'codex') dot.append(icon('claude', 10));
          mark.append(dot);
          (here.querySelector('.info b') || here).append(mark);
        }
      }
      for (const el of new Set([...document.querySelectorAll('#columns .touched, #columns .trail'), ...want.keys()])) {
        const w = want.get(el);
        el.classList.toggle('touched', !!w?.now);
        el.classList.toggle('trail', !!w && !w.now);
        if (w) el.style.setProperty('--agent', w.color); else el.style.removeProperty('--agent');
      }
      for (const [who, steps] of state) {
        const color = colorOf(who), seen = placed(steps).slice(-(TRAIL + 1));
        if (seen.length < 2) continue;
        const pts = seen.slice(1).flatMap((m, i) => route(seen[i], m));
        const trail = document.createElementNS(SVG, 'path');
        trail.setAttribute('d', pts.map((q, i) => (i ? 'L' : 'M') + q.x + ' ' + q.y).join(''));
        trail.style.stroke = color;
        trails.append(trail);
      }
    }
    // 머리의 상태 줄: 에이전트마다 한 줄로 지금 누가 무엇을 하는지
    function status(note) {
      const time = at => new Date(at).toLocaleTimeString(say('locale'), {hour: '2-digit', minute: '2-digit', second: '2-digit'});
      const items = [...state].map(([who, steps]) => {
        const m = steps.at(-1), li = make('li');
        const where = m.node != null ? nameOf(files[m.node].id) : m.outside ? say('outside', {path: m.outside}) : '';
        li.style.setProperty('--agent', colorOf(who));
        li.append(make('i'), [agentName(m), OPS[m.op] || m.op, where, time(m.at)].filter(Boolean).join(' · '));
        return li;
      });
      if (!items.length) items.push(make('li', 'empty', say('noAgents')));
      if (note) items.unshift(make('li', 'note', note));
      $('agents').replaceChildren(...items);
    }
    function update(data) {
      if (!data) {
        frozen = true;
        stop();
        if (!$('agents').hidden) status($('live').getAttribute('aria-pressed') === 'true' ? say('disconnected') : say('livePaused'));
        return;
      }
      frozen = false;
      pause.hidden = replaying;
      $('agents').hidden = false;
      const moves = data.moves, top = moves.at(-1)?.seq ?? 0;
      // 처음 받은 기록과 서버가 다시 켜져 번호가 줄어든 기록은 점을 움직이지 않고 자리만 켠다
      const fresh = lastSeq == null || top < lastSeq ? [] : moves.filter(m => m.seq > lastSeq);
      lastSeq = top;
      state = new Map();
      for (const m of moves) (state.get(m.who) ?? state.set(m.who, []).get(m.who)).push(m);
      redraw();
      status();
      const agents = [], flights = [];
      for (const [who, steps] of state) {
        const mine = placed(steps), go = mine.filter(m => fresh.includes(m)).slice(-TRAIL);
        go.forEach((m, i) => timers.push(setTimeout(() => travel(colorOf(who), route(mine[mine.indexOf(m) - 1], m)), i * 750)));
        // 유니버스 뷰에는 지도 점에 닿은 걸음만 넘긴다(폴더 이름 자리는 점이 없다)
        const onMap = steps.filter(m => idOf(m) && rows[idOf(m)]), now = onMap.at(-1);
        agents.push({color: colorOf(who), ids: onMap.slice(-(TRAIL + 1)).map(idOf), tag: now ? agentName(now) + ' ' + OPS[now.op] : ''});
        onMap.filter(m => fresh.includes(m)).slice(-TRAIL).forEach(m => flights.push({color: colorOf(who), from: idOf(onMap[onMap.indexOf(m) - 1] || {}), to: idOf(m)}));
      }
      uni?.update(agents, flights);
    }
    // 되감기·멈춤·실시간 끄기: 예약된 이동과 날고 있는 점을 지운다
    function stop() {
      timers.forEach(clearTimeout);
      timers = [];
      dots.replaceChildren();
      uni?.stop();
    }
    return {update, stop, redraw: () => redraw()};
  })();
  // 재생: 정적 페이지는 실시간 보기를 못 하므로, 기록해 둔 실제 세션 하나에서 지도 파일에 닿은 사건을 같은 화면 표시로 다시 보인다
  // 같은 시간대에 같은 레포를 만진 세션 여럿(live/replay.py가 고른 구간)을 한 타임라인으로 합쳐, 에이전트마다 색과 이름표를 따로 보인다.
  // 사건 사이 실제 간격은 1x에서 1.5~4초로 줄이거나 늘린다. 사건 하나가 적어도 1.5초 머문다. 시각은 실제 기록 시각을 그대로 보인다
  var replaying = !!(graph.static && graph.replay?.moves?.length && $('replay'));
  if (replaying) {
    const rec = graph.replay, bar = $('replay');
    const play = bar.querySelector('.play'), seek = bar.querySelector('.seek');
    const moves = rec.moves.map(([t, op, node, k], i) => ({seq: i + 1, who: [rec.agents[k].place, rec.agents[k].who].filter(Boolean).join('·'), agent: rec.agents[k].agent,
      at: new Date(Date.parse(rec.start) + t * 1000).toISOString(), op, node, outside: null}));
    let acc = 0;
    const when = rec.moves.map(([t], i, list) => acc += i ? Math.min(4, Math.max(1.5, t - list[i - 1][0])) : 0);
    const total = acc + 1.5;
    let pos = 0, speed = 1, playing = false, shown = -1, last = 0;
    const day = new Intl.DateTimeFormat(say('locale'), {month: 'long', day: 'numeric'}), clock = new Intl.DateTimeFormat(say('locale'), {hour: '2-digit', minute: '2-digit', hour12: false});
    const [from, to] = [new Date(rec.start), new Date(rec.end)];
    bar.querySelector('.about').textContent = say('replayAbout', {agents: rec.agents.length, day: day.format(from), from: clock.format(from), to: clock.format(to), count: rec.count});
    bar.querySelector('.about').title = say('replayNote');
    seek.max = total;
    const show = () => {
      let n = 0;
      while (n < when.length && when[n] <= pos) n++;
      if (n !== shown) { shown = n; live.update({moves: moves.slice(0, n)}); }
      seek.value = pos;
      seek.setAttribute('aria-valuetext', say('seekText', {n, total: moves.length}));
    };
    const button = () => {
      play.setAttribute('aria-pressed', playing);
      play.replaceChildren(icon(playing ? 'pause' : 'play', 16), make('span', null, say(playing ? 'pause' : pos >= total ? 'playAgain' : 'play')));
    };
    const tick = now => {
      // 정적 묶음에서 다른 지도 탭으로 바꾸면 이 화면은 문서에서 빠진다. 그때 재생을 멈춘다
      if (!playing || !bar.isConnected) return;
      // 탭을 가렸다 돌아와도 한꺼번에 건너뛰지 않게 한 번에 0.25초까지만 나아간다
      pos = Math.min(total, pos + Math.min(0.25, (now - last) / 1000) * speed);
      last = now;
      show();
      if (pos >= total) { playing = false; button(); } else requestAnimationFrame(tick);
    };
    const setPlaying = on => {
      if (on && pos >= total) { pos = 0; shown = -1; }
      playing = on;
      if (!on) live.stop();
      button();
      if (on) { last = performance.now(); requestAnimationFrame(tick); }
    };
    play.onclick = () => setPlaying(!playing);
    seek.oninput = () => { live.stop(); pos = +seek.value; show(); button(); };
    bar.querySelectorAll('.speeds button').forEach(b => b.onclick = () => {
      speed = +b.dataset.speed;
      bar.querySelectorAll('.speeds button').forEach(o => o.setAttribute('aria-pressed', o === b));
    });
    bar.hidden = false;
    live.update({moves: []});
    show();
    setPlaying(true);
  }
  {
    const hold = $('hold'), play = $('replay').querySelector('.play');
    const target = () => !$('replay').hidden ? play : !pause.hidden ? pause : null;
    const sync = () => {
      const t = target(), going = t === play ? t.getAttribute('aria-pressed') === 'true' : t === pause && pause.getAttribute('aria-pressed') !== 'true';
      hold.hidden = !t;
      hold.setAttribute('aria-label', say(going ? 'hold' : 'resume'));
      hold.querySelector('img').replaceWith(icon(going ? 'pause-fill' : 'play', 16));
    };
    hold.onclick = () => { target()?.click(); sync(); };
    new MutationObserver(sync).observe(document.querySelector('header'), {attributes: true, subtree: true, attributeFilter: ['aria-pressed', 'hidden']});
    new MutationObserver(sync).observe($('replay'), {attributes: true, subtree: true, attributeFilter: ['aria-pressed', 'hidden']});
    sync();
  }
  window.workMap.bindActivity(changed => {
    const ids = new Set([...changed].map(i => files[i]?.id));
    for (const [id, row] of Object.entries(rows)) row.classList.toggle('changed', ids.has(id));
  }, i => rows[files[i]?.id]?.click(), live.update);
  pause.onclick = () => {
    $('live').click();
    const on = $('live').getAttribute('aria-pressed') === 'true';
    pause.setAttribute('aria-pressed', !on);
    pause.querySelector('img').src = 'icons/' + (on ? 'pause' : 'play') + '.svg';
    pause.querySelector('span').textContent = say(on ? 'livePause' : 'liveResume');
  };
  // 정적 열기(--static)는 실시간 보기를 켜지 않고 멈춤 단추도 숨긴 채 둔다
  if (!graph.static) $('live').click();
  // 글자 줄바꿈이나 글꼴이 바뀌면 줄 위치가 바뀌므로 선을 다시 잰다
  // 크기가 바뀌는 동안은 고른 순서로 바로 그리고, 250ms 멈추면 순서를 다시 고른다(고르기는 수백 ms 걸린다)
  // 지도를 바꾸면 이 보드의 칸은 문서에서 빠진다. 남은 예약이 새 화면을 덮지 않게 그때는 그리지 않는다
  let settle;
  const cols = $('columns'), redraw = full => { if (cols.isConnected) drawLines(full); };
  new ResizeObserver(() => { redraw(false); clearTimeout(settle); settle = setTimeout(redraw, 250); }).observe(cols);
  document.fonts?.ready.then(() => redraw());
}
