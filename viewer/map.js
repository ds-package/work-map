const byId = id => document.getElementById(id);
const board = byId('board');
const element = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
const graph = fetch('structure').then(response => response.json());
const buttons = [];
let selected = 0;
let entries = [];
const wide = matchMedia('(min-width:1000px)');
let activeRoute;
function drawEdges() {
  const svg = byId('edges');
  svg.replaceChildren();
  if (!activeRoute || !wide.matches || !board.classList.contains('matrix')) return;
  const origin = board.getBoundingClientRect();
  for (let i = activeRoute.start; i < activeRoute.end - 1; i++) {
    const item = buttons[i].parentElement;
    const from = item.getBoundingClientRect();
    const to = buttons[i + 1].getBoundingClientRect();
    const x1 = from.left - origin.left + from.width / 2;
    const x2 = to.left - origin.left + to.width / 2;
    const y1 = from.bottom - origin.top;
    const y2 = to.top - origin.top;
    const edge = document.createElementNS(svg.namespaceURI, 'path');
    edge.setAttribute('d', 'M' + x1 + ' ' + y1 + ' V' + (y1 + y2) / 2 + ' H' + x2 + ' V' + y2);
    edge.setAttribute('class', item.className + (i === selected ? ' current' : ''));
    svg.append(edge);
  }
}
function select(nodes, index) {
  selected = index;
  const node = nodes[index];
  buttons.forEach((button, i) => button.setAttribute('aria-pressed', i === index));
  const route = entries.find(entry => index >= entry.start && index < entry.end);
  const start = route?.start ?? 0;
  const end = route?.end ?? nodes.length;
  if (route) {
    if (activeRoute !== route) {
      activeRoute = route;
      const lanes = [...new Set(nodes.slice(start, end).map(n => n.lane))];
      const matrix = lanes.length <= 3;
      board.classList.toggle('matrix', matrix);
      byId('lanes').replaceChildren(...(matrix ? lanes.map(lane => element('strong',lane)) : []));
      board.style.gridTemplateColumns = byId('lanes').style.gridTemplateColumns =
        'repeat(' + lanes.length + ', minmax(0,1fr))';
      for (let i = start; i < end; i++) {
        const row = buttons[i].parentElement;
        row.style.gridColumn = lanes.indexOf(nodes[i].lane) + 1;
        row.style.gridRow = i - start + 1;
      }
    }
    byId('routeTitle').textContent = route.question;
    byId('count').textContent = (end - start) + '단계';
    [...byId('entries').children].forEach((button, i) =>
      button.setAttribute('aria-pressed', entries[i] === route));
    buttons.forEach((button, i) => {
      button.parentElement.hidden = i < start || i >= end;
      button.parentElement.classList.toggle('visited', i >= start && i < index);
    });
    drawEdges();
  }
  byId('position').textContent = (index - start + 1) + ' / ' + (end - start);
  byId('label').textContent = node.label;
  byId('evidence').textContent = node.file + ':' + node.line;
  byId('evidence').href = 'evidence/' + index;
  const next = index + 1 < end && nodes[index + 1];
  byId('relation').textContent = next ? node.next + ' → ' + next.file.split('/').pop() : '호출 경로의 마지막 줄입니다.';
  byId('prev').disabled = index === start;
  byId('next').disabled = !next;
  byId('source').textContent = '근거를 읽는 중…';
  fetch('evidence/' + index).then(response => {
    if (!response.ok) throw Error();
    return response.text();
  }).then(text => {
    if (selected === index) byId('source').textContent = text.split('\n').slice(3).join('\n');
  }).catch(() => {
    if (selected === index) byId('source').textContent = '근거 줄을 불러올 수 없습니다.';
  });
}
if (board) graph.then(({nodes, question, commit, demo, entries: routes = []}) => {
  entries = routes;
  if (entries.length) {
    document.body.classList.add('repository');
    new ResizeObserver(drawEdges).observe(board);
    byId('entries').hidden = false;
    byId('routeTitle').hidden = false;
    entries.forEach(entry => {
      const link = element('button', entry.title);
      link.append(element('small', nodes[entry.start].file.split('/').pop()));
      link.onclick = () => select(nodes, entry.start);
      byId('entries').append(link);
    });
    byId('activityPanel').open = true;
    document.querySelector('.detail').append(byId('activityPanel'));
  }
  const narrow = matchMedia('(max-width:740px)');
  function showEvidence() {
    byId('label').focus({preventScroll:true});
    byId('label').closest('section').scrollIntoView({block:'nearest'});
  }
  if (demo) {
    byId('demo').hidden = false;
    byId('sample').hidden = false;
    const reading = location.pathname.endsWith('/read/');
    const base = reading ? '../' : './';
    byId('appLink').href = base + 'app/';
    byId('writeLink').href = base;
    byId('readLink').href = base + 'read/';
    byId(reading ? 'readLink' : 'writeLink').setAttribute('aria-current','page');
    byId('changed').onclick = () => {
      select(nodes, nodes.length - 1);
      showEvidence();
    };
  } else {
    byId('activityPanel').hidden = false;
  }
  byId('question').textContent = question;
  byId('commit').textContent = commit.slice(0,12);
  byId('count').textContent = nodes.length + '단계';
  nodes.forEach((node, i) => {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.append(element('small', node.lane), element('strong', node.label),
      element('code', node.file.split('/').pop() + ':' + node.line));
    button.onclick = () => {
      select(nodes, i);
      if (narrow.matches) showEvidence();
    };
    if (node.next === '학습 순서') item.className = 'learning';
    if (node.next.startsWith('설정 참조') || node.next.startsWith('지침 참조')) item.className = 'reference';
    buttons.push(button);
    item.append(button);
    if (node.next) item.append(element('span', node.next));
    board.append(item);
  });
  for (const [id, offset] of [['next', 1], ['prev', -1]]) {
    byId(id).onclick = () => {
      select(nodes, selected + offset);
      if (byId(id).disabled) byId(offset === 1 ? 'prev' : 'next').focus();
    };
  }
  select(nodes, 0);
}).catch(() => { byId('question').textContent = '호출 경로를 불러올 수 없습니다.'; });
function bindActivity(markChanged, openChange, onLive) {
  const states = {working:'작업 중',waiting:'사람 확인을 기다리는',blocked:'사람 확인을 기다리는',done:'할 일을 마친',unknown:'상태를 모르는'};
  const now = {working:'작업 중',waiting:'사람 확인 기다림',blocked:'사람 확인 기다림',done:'할 일 마침',unknown:'상태 모름'};
  const who = agent => agent === 'claude' ? 'Claude' : agent === 'codex' ? 'Codex' : agent;
  const clock = value => value ? new Date(value).toLocaleTimeString() : '아직 확인 안 함';
  let lastOrca = null;
  let enabled = false, generation = 0, timer;
  async function poll(epoch) {
    if (!enabled || document.hidden || generation !== epoch) return;
    let delay = 2000;
    try {
      const response = await fetch('activity', {signal: AbortSignal.timeout(8000)});
      if (!response.ok) throw Error();
      const data = await response.json(), {rows,orcaAt,partial} = data;
      const {nodes, files, commit} = await graph;
      const mapped = files || nodes;
      if (generation !== epoch) return;
      lastOrca = orcaAt;
      // shortcut: 매번 서버가 가진 기록 전부(최대 500개)를 받는다. 로컬 한 대라 충분하고, 서버가 다시 켜져 번호가 바뀌어도 어긋나지 않는다
      onLive?.({rows, moves: data.moves || [], talks: data.talks || [], logs: data.logs, logAt: data.logAt, orcaAt, bots: data.bots});
      const available = rows.every(row => row.agents !== null);
      byId('status').textContent = (available ? clock(orcaAt) + ' 확인' : orcaAt ? 'Orca 연결이 끊김 · 마지막 확인 ' + clock(orcaAt) : 'Orca를 확인할 수 없음') + (partial ? ' · 일부만 보임' : '');
      const changed = new Set(rows.flatMap(row => row.git?.nodes || []));
      markChanged(changed);
      const observed=byId('observed');
      if (observed) {
        const agents=rows.flatMap(row=>row.agents || []);
        const counts=Object.entries(states).filter(([key])=>key!=='blocked').map(([key,label])=>{
          const count=agents.filter(agent=>states[agent.state]===label).length;
          return count ? label+' AI '+count+'명' : '';
        }).filter(Boolean);
        if (!agents.length) counts.push(available?'일하는 AI 없음':'AI 상태를 알 수 없음');
        const outside=rows.reduce((sum,row)=>sum+(row.git?.outside||0),0);
        counts.push(rows.some(row=>row.git)?'지도에서 바뀐 파일 '+changed.size+'개'+(outside?' · 지도 밖에서 바뀐 파일 '+outside+'개':''):'바뀐 파일을 확인할 수 없음');
        observed.textContent=counts.join(' · ');
      }
      const focused = document.activeElement.dataset.badge;
      let restoreFocus;
      let others = 0;
      const parts = rows.map(row => {
        const section = document.createElement('section');
        // 이름이 오면 Orca 작업 공간 이름을, 없으면 이 지도를 연 공간인지만 보인다
        section.append(element('strong',row.name || (row.current ? '이 지도를 연 작업 공간' : '다른 작업 공간 ' + (++others))));
        section.append(element('p',row.agents === null ? 'AI 상태를 확인할 수 없음' : row.agents.map(a=>who(a.agent)+' '+a.id+' '+now[a.state]).join(' · ') || '일하는 AI 없음'));
        if (row.git) {
          section.append(element('p',row.git.nodes.length+row.git.outside ? '아직 커밋하지 않은 파일: 지도 안 '+row.git.nodes.length+'개, 지도 밖 '+row.git.outside+'개 · 누가 고쳤는지 모름' : '아직 커밋하지 않은 파일 없음'));
          row.git.nodes.forEach(i => {
            const badge = element('button',mapped[i].label+' · 지도에서 보기');
            badge.dataset.badge = row.id + '/' + i;
            if (badge.dataset.badge === focused) restoreFocus = badge;
            badge.onclick = () => openChange(i);
            section.append(badge);
          });
        }
        section.append(element('small',(row.git ? '변경 확인 ' : '변경을 확인할 수 없음 · 마지막 확인 ')+clock(row.gitAt) +
          (row.head ? ' · 커밋 ' + row.head.slice(0, 8) + (row.head === commit ? '(지도 근거와 같음)' : '(지도 근거와 다름)') : '')));
        return section;
      });
      byId('rows').replaceChildren(...parts);
      if (focused) (restoreFocus || byId('live')).focus({preventScroll:true});
      if (!available || rows.some(row => !row.git)) delay = 6000;
    } catch {
      if (generation !== epoch) return;
      onLive?.(null);
      byId('status').textContent = '지도 서버와 연결이 끊김 · 마지막 확인 ' + clock(lastOrca);
      delay = 6000;
    }
    if (generation === epoch) timer = setTimeout(()=>poll(epoch),delay);
  }
  function refresh() {
    clearTimeout(timer);
    poll(++generation);
  }
  byId('live').onclick = () => {
    enabled = !enabled;
    byId('live').setAttribute('aria-pressed',enabled);
    byId('live').textContent = enabled ? '실시간 보기 끄기' : '실시간 보기 켜기';
    byId('status').textContent = enabled ? '확인하는 중' : '꺼짐 · 마지막으로 확인한 결과';
    // 실시간 이름표는 지금 확인한 것만 보인다
    if (!enabled) onLive?.(null);
    refresh();
  };
  document.addEventListener('visibilitychange',refresh);
  return () => {
    enabled = false;
    clearTimeout(timer);
    document.removeEventListener('visibilitychange',refresh);
  };
}
if (board) {
  bindActivity(changed => buttons.forEach((button, i) =>
    button.classList.toggle('changed', changed.has(i))), i => {
    buttons[i].click();
    if (!matchMedia('(max-width:740px)').matches) buttons[i].focus();
  });
} else {
  window.workMap = {graph, bindActivity};
}
