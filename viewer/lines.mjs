// 선 검사: 열린 지도 보드를 헤드리스 Chrome 1440×900에서 그려 선의 겹침·엇갈림·글자 위 지나감·뭉침을 센다.
// map.py --check-lines가 정적 서버를 띄운 뒤 `node lines.mjs <주소>`로 부른다. 기준을 넘으면 종료 코드 1.
import {spawn} from 'node:child_process';
import {mkdtempSync, readFileSync, rmSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const [url, ...rest] = process.argv.slice(2);
const flag = (name, value) => { const i = rest.indexOf(name); return i < 0 ? value : Number(rest[i + 1]); };
const WIDTH = flag('--width', 1440), HEIGHT = flag('--height', 900), MAX_CROSS = flag('--max-crossings', -1);
const full = rest.includes('--full');
const CHROME = process.env.CHROME_BIN || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
if (!url || !existsSync(CHROME)) {
  console.log(url ? 'error: Chrome not found\nhelp: set CHROME_BIN to the Chrome executable path' : 'usage: node lines.mjs <map url> [--max-crossings N] [--full] [--shot file.png]');
  process.exit(2);
}

const dir = mkdtempSync(join(tmpdir(), 'work-map-lines-'));
const chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + dir,
  '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars', 'about:blank'], {stdio: 'ignore'});
// Chrome이 끝난 뒤에 프로필을 지운다. 끝나지 않으면 2초 뒤 강제로 끝낸다
const exited = new Promise(r => chrome.once('exit', r));
let closing = false;
const done = async code => {
  if (closing) return;
  closing = true;
  chrome.kill();
  const late = setTimeout(() => chrome.kill('SIGKILL'), 2000);
  await exited;
  clearTimeout(late);
  rmSync(dir, {recursive: true, force: true});
  process.exit(code);
};
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => done(130));
// 전체 시간 제한: 화면이 멈추거나 연결이 끊겨도 60초 안에 끝낸다
setTimeout(() => { console.log('error: the line check did not finish in 60 seconds'); done(2); }, 60000).unref();
try {
  let port;
  for (let i = 0; i < 100 && !port; i++) {
    await new Promise(r => setTimeout(r, 100));
    try { port = readFileSync(join(dir, 'DevToolsActivePort'), 'utf8').split('\n')[0]; } catch {}
  }
  const page = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(t => t.type === 'page');
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r, j) => { socket.addEventListener('open', r, {once: true}); socket.addEventListener('error', () => j(Error('Chrome connection failed')), {once: true}); });
  const closed = new Promise((_, j) => socket.addEventListener('close', () => j(Error('Lost the Chrome connection')), {once: true}));
  closed.catch(() => {});
  let id = 0;
  const call = (method, params) => new Promise((resolve, reject) => {
    const n = ++id;
    const on = ({data}) => { const m = JSON.parse(data); if (m.id !== n) return; socket.removeEventListener('message', on); m.error ? reject(m.error) : resolve(m.result); };
    socket.addEventListener('message', on);
    socket.send(JSON.stringify({id: n, method, params}));
    closed.catch(reject);
    setTimeout(() => reject(Error(method + ' no response')), 15000);
  });
  await call('Emulation.setDeviceMetricsOverride', {width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false});
  await call('Page.navigate', {url});
  // 선은 글꼴을 다 읽고 다시 그려지므로, 선 수가 두 번 연속 같을 때 잰다
  let result, last = -1;
  for (let i = 0; i < 40; i++) {
    await new Promise(r => setTimeout(r, 300));
    const {result: {value}} = await call('Runtime.evaluate', {returnByValue: true, awaitPromise: true,
      expression: `document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))).then(() => Object.assign(window.workMapLines(), {chosen: document.documentElement.dataset.lines === 'chosen'}))`});
    // 칸이 그려진 뒤 선 수가 두 번 같으면 잰다. 연결이 없는 지도는 선 0개로 잰다
    if (value?.columns && value.chosen && value.lines === last) { result = value; break; }
    last = value?.lines ?? -1;
  }
  const shot = rest.includes('--shot') ? rest[rest.indexOf('--shot') + 1] : null;
  if (shot) {
    const {data} = await call('Page.captureScreenshot', {format: 'png'});
    (await import('node:fs')).writeFileSync(shot, Buffer.from(data, 'base64'));
  }
  // 시험용: 파일에 적은 식을 잰 화면에서 돌려 값을 찍는다(test_map.py가 쓴다)
  if (rest.includes('--eval')) {
    const {result: {value}, exceptionDetails} = await call('Runtime.evaluate', {returnByValue: true, awaitPromise: true, expression: readFileSync(rest[rest.indexOf('--eval') + 1], 'utf8')});
    console.log('eval: ' + JSON.stringify(exceptionDetails ? exceptionDetails.exception?.description : value));
  }
  socket.close();
  if (!result) { console.log('error: no board lines found\nhelp: check that the url is a view a6 board map'); done(2); }
  else {
    // 엇갈림 기준: 선 하나에 평균 한 번까지. 겹침·글자 위 지나감·뭉침은 하나도 허용하지 않는다
    const limit = MAX_CROSS >= 0 ? MAX_CROSS : result.lines;
    const fails = [['overlap', 0], ['text', 0], ['clump', 0], ['crossing', limit]].filter(([k, max]) => result[k].length > max);
    console.log(`lines: ${result.lines} · overlap ${result.overlap.length} · crossing ${result.crossing.length}/${limit} · text ${result.text.length} · clump ${result.clump.length} · screen ${WIDTH}x${HEIGHT}`);
    for (const k of ['overlap', 'text', 'clump', 'crossing']) {
      if (!result[k].length) continue;
      const list = full ? result[k] : result[k].slice(0, 6);
      console.log(`${k}[${result[k].length}]:`);
      for (const item of list) console.log('  ' + item);
      if (list.length < result[k].length) console.log(`  … ${result[k].length - list.length} more, --full for all`);
    }
    console.log(fails.length ? 'fail: ' + fails.map(([k, max]) => `${k} ${result[k].length} > ${max}`).join(', ') : 'ok');
    done(fails.length ? 1 : 0);
  }
} catch (error) {
  console.log('error: line check failed · ' + String(error?.message ?? error).slice(0, 120));
  done(2);
}
