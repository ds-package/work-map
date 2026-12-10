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
    byId('count').textContent = (end - start) + ' steps';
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
  byId('relation').textContent = next ? node.next + ' → ' + next.file.split('/').pop() : 'This is the last line of the call path.';
  byId('prev').disabled = index === start;
  byId('next').disabled = !next;
  byId('source').textContent = 'Reading the evidence…';
  fetch('evidence/' + index).then(response => {
    if (!response.ok) throw Error();
    return response.text();
  }).then(text => {
    if (selected === index) byId('source').textContent = text.split('\n').slice(3).join('\n');
  }).catch(() => {
    if (selected === index) byId('source').textContent = 'Could not load the evidence line.';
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
  byId('count').textContent = nodes.length + ' steps';
  nodes.forEach((node, i) => {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.append(element('small', node.lane), element('strong', node.label),
      element('code', node.file.split('/').pop() + ':' + node.line));
    button.onclick = () => {
      select(nodes, i);
      if (narrow.matches) showEvidence();
    };
    if (node.next === 'Learning order') item.className = 'learning';
    if (node.next.startsWith('Settings reference') || node.next.startsWith('Guide reference')) item.className = 'reference';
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
}).catch(() => { byId('question').textContent = 'Could not load the call path.'; });
function bindActivity(markChanged, openChange, onLive) {
  const states = {working:'working',waiting:'waiting for a person',blocked:'waiting for a person',done:'done',unknown:'unknown'};
  const now = {working:'working',waiting:'waiting for a person',blocked:'waiting for a person',done:'done',unknown:'unknown'};
  const who = agent => agent === 'claude' ? 'Claude' : agent === 'codex' ? 'Codex' : agent;
  const clock = value => value ? new Date(value).toLocaleTimeString('en-US') : 'not checked yet';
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
      byId('status').textContent = (available ? 'checked ' + clock(orcaAt) : orcaAt ? 'Lost Orca · last checked ' + clock(orcaAt) : 'Cannot reach Orca') + (partial ? ' · partly shown' : '');
      const changed = new Set(rows.flatMap(row => row.git?.nodes || []));
      markChanged(changed);
      const observed=byId('observed');
      if (observed) {
        const agents=rows.flatMap(row=>row.agents || []);
        const counts=Object.entries(states).filter(([key])=>key!=='blocked').map(([key,label])=>{
          const count=agents.filter(agent=>states[agent.state]===label).length;
          return count ? count+' AI '+label : '';
        }).filter(Boolean);
        if (!agents.length) counts.push(available?'No AI working':'AI status unknown');
        const outside=rows.reduce((sum,row)=>sum+(row.git?.outside||0),0);
        counts.push(rows.some(row=>row.git)?changed.size+' changed files on the map'+(outside?' · '+outside+' changed outside the map':''):'Cannot check changed files');
        observed.textContent=counts.join(' · ');
      }
      const focused = document.activeElement.dataset.badge;
      let restoreFocus;
      let others = 0;
      const parts = rows.map(row => {
        const section = document.createElement('section');
        // 이름이 오면 Orca 작업 공간 이름을, 없으면 이 지도를 연 공간인지만 보인다
        section.append(element('strong',row.name || (row.current ? 'Workspace that opened this map' : 'Other workspace ' + (++others))));
        section.append(element('p',row.agents === null ? 'Cannot check AI status' : row.agents.map(a=>who(a.agent)+' '+a.id+' '+now[a.state]).join(' · ') || 'No AI working'));
        if (row.git) {
          section.append(element('p',row.git.nodes.length+row.git.outside ? 'Uncommitted files: '+row.git.nodes.length+' on the map, '+row.git.outside+' outside · editor unknown' : 'No uncommitted files'));
          row.git.nodes.forEach(i => {
            const badge = element('button',mapped[i].label+' · show on map');
            badge.dataset.badge = row.id + '/' + i;
            if (badge.dataset.badge === focused) restoreFocus = badge;
            badge.onclick = () => openChange(i);
            section.append(badge);
          });
        }
        section.append(element('small',(row.git ? 'Changes checked ' : 'Cannot check changes · last checked ')+clock(row.gitAt) +
          (row.head ? ' · commit ' + row.head.slice(0, 8) + (row.head === commit ? ' (same as the map evidence)' : ' (differs from the map evidence)') : '')));
        return section;
      });
      byId('rows').replaceChildren(...parts);
      if (focused) (restoreFocus || byId('live')).focus({preventScroll:true});
      if (!available || rows.some(row => !row.git)) delay = 6000;
    } catch {
      if (generation !== epoch) return;
      onLive?.(null);
      byId('status').textContent = 'Lost the map server · last checked ' + clock(lastOrca);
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
    byId('live').textContent = enabled ? 'Turn off live view' : 'Turn on live view';
    byId('status').textContent = enabled ? 'Checking' : 'Off · last checked result';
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
