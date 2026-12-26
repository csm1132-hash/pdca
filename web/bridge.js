// app.js가 부르는 /api 요청을 서버 대신 이 브라우저의 worker로 보낸다.
(() => {
  const worker = new Worker('./worker.js', { type: 'module' }), waiting = new Map(), direct = window.fetch.bind(window);
  let seq = 0, failed;
  const PPTX = 'application/vnd.openxmlformats-officedocument.presentationml.presentation';
  const settle = (id, status, text) => { waiting.get(id)?.(new Response(text, { status, headers: { 'Content-Type': 'application/json' } })); waiting.delete(id); };
  worker.onmessage = ({ data }) => {
    if (data.detail) console.error(data.detail);
    if (data.failed) { failed = data.failed; for (const id of [...waiting.keys()]) settle(id, 503, JSON.stringify({ error: failed })); return; }
    if (data.ready) { navigator.storage?.persist?.(); return; }
    if (data.file) {
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([data.file], { type: PPTX }));
      a.download = JSON.parse(data.text).path.split('/').pop(); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    }
    settle(data.id, data.status, data.text);
  };
  worker.onerror = () => { failed = '앱을 준비하지 못했습니다. 최신 Chrome이나 Edge에서 새로 고쳐 주세요.'; for (const id of [...waiting.keys()]) settle(id, 503, JSON.stringify({ error: failed })); };
  window.fetch = async (url, options = {}) => {
    if (!String(url).startsWith('/api/')) return direct(url, options);
    if (failed) return new Response(JSON.stringify({ error: failed }), { status: 503 });
    const body = options.body === undefined ? null : await new Response(options.body).arrayBuffer(), id = ++seq;
    return new Promise((ok) => { waiting.set(id, ok); worker.postMessage({ id, url: String(url), body, kind: options.headers?.['Content-Type'] ?? '' }); });
  };
})();
