// 앱의 Python 코드를 브라우저 안에서 실행하고, 데이터는 이 브라우저의 IndexedDB에만 저장한다.
import { loadPyodide } from './pyodide/pyodide.mjs';

const HOME = '/home/pdca';
let py, handle;
const sync = (load) => new Promise((ok, no) => py.FS.syncfs(load, (e) => e ? no(e) : ok()));

/* 두 탭이 같은 데이터를 번갈아 덮어쓰지 않게 한 탭만 쓴다. 새로 고침은 잠깐 기다리면 풀린다 */
function claim() {
  return new Promise((ok, no) => {
    const stop = new AbortController(), t = setTimeout(() => stop.abort(), 4000);
    navigator.locks.request('pdca-data', { signal: stop.signal }, () => { clearTimeout(t); ok(); return new Promise(() => {}); })
      .catch(() => no(new Error('다른 탭에서 이미 열려 있습니다. 그 탭을 쓰거나 닫은 뒤 새로 고쳐 주세요.')));
  });
}
async function boot() {
  await claim();
  py = await loadPyodide({ indexURL: new URL('./pyodide/', import.meta.url).href });
  const { wheels } = await (await fetch('./pyodide/extra.json')).json();
  const [app] = await Promise.all([fetch('./app.zip').then((r) => r.arrayBuffer()),
    py.loadPackage(['lxml', 'pillow', 'typing-extensions', ...wheels.map((w) => new URL(`./pyodide/${w}`, import.meta.url).href)])]);
  py.FS.mkdirTree('/app'); py.FS.mkdirTree(HOME);
  py.unpackArchive(app, 'zip', { extractDir: '/app' });
  py.FS.mount(py.FS.filesystems.IDBFS, {}, HOME);
  await sync(true);
  py.runPython(`import sys; sys.path.insert(0, '/app')\nfrom pdca import web\nweb.start('${HOME}')`);
  handle = py.runPython('lambda url, raw, kind: web.handle(url, None if raw is None else raw.to_bytes(), kind)');
  await sync(false);
}
const ready = boot();
ready.then(() => postMessage({ ready: true }), (e) => postMessage({ failed: e.message.includes('탭') ? e.message : '앱을 준비하지 못했습니다. 최신 Chrome이나 Edge에서 새로 고쳐 주세요.', detail: String(e) }));

let queue = Promise.resolve();
onmessage = ({ data: { id, url, body, kind } }) => {
  queue = queue.then(async () => {
    await ready;
    const result = handle(url, body ? new Uint8Array(body) : undefined, kind), [status, text] = result.toJs();
    result.destroy();
    let file;
    if (status === 200 && url === '/api/open') file = py.FS.readFile(JSON.parse(text).path);
    if (body) await sync(false);
    postMessage({ id, status, text, file });
  }).catch((e) => postMessage({ id, status: 500, text: JSON.stringify({ error: '브라우저에 저장하지 못했습니다. 저장 공간이나 시크릿 모드 여부를 확인해 주세요.' }), detail: String(e) }));
};
