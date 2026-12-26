import ICONS from './icons.js';

const DAYS = '월화수목금토일';
const STATUS = { todo: '예정', doing: '진행중', done: '완료', carried: '이월', dropped: '취소' };
const PPTX = 'application/vnd.openxmlformats-officedocument.presentationml.presentation';
const $ = (s) => document.querySelector(s);
let S, week = '', filter = 'all', mailFilter = 'all', plannerNext = false, hideDone = true, urgentOnly = false;
const opened = new Set(), MAIL_PAGE = 8;
let mailShown = MAIL_PAGE;

/* ---- 도구. 문자열은 항상 텍스트 노드로 넣어 메일 속 HTML이 실행되지 않게 한다 */
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(typeof props === 'string' ? { class: props } : props ?? {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'value' || k === 'checked') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(9).filter((x) => x != null && x !== false && x !== ''));
  return el;
}
function icon(name) {
  const ns = 'http://www.w3.org/2000/svg', s = document.createElementNS(ns, 'svg'), p = document.createElementNS(ns, 'path');
  s.setAttribute('viewBox', '0 -960 960 960'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', ICONS[name]); s.append(p);
  return s;
}
const parse = (iso) => new Date(`${iso}T00:00:00`);
const addDays = (iso, n) => { const d = parse(iso); d.setDate(d.getDate() + n); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((x) => String(x).padStart(2, '0')).join('-'); };
const diff = (a, b) => Math.round((parse(a) - parse(b)) / 864e5);
const dot = (iso) => `${iso.slice(5, 7)}.${iso.slice(8, 10)}`;
const dayName = (iso) => DAYS[(parse(iso).getDay() + 6) % 7];
const span = (t, sep = ' – ') => !t.due ? '날짜 없음' : !t.start || t.start === t.due ? dot(t.due) : `${dot(t.start)}${sep}${dot(t.due)}`;
const isOpen = (t) => t.status === 'todo' || t.status === 'doing';
const isCurrent = () => S.week.start === S.this.start;
const results = () => S.week.tasks;
const plans = () => S.next.tasks.filter((t) => t.status !== 'dropped').sort((a, b) => b.priority - a.priority);
function urgency(t) {
  if (!t.due || t.status === 'done' || t.status === 'dropped') return null;
  const d = diff(t.due, S.today);
  if (d < 0) return { text: `${-d}일 지연`, cls: 'late', urgent: true };
  if (d === 0) return { text: '오늘 마감', cls: 'late', urgent: true };
  return d <= 2 ? { text: `D-${d} 시급`, cls: 'soon', urgent: true } : { text: `D-${d}`, cls: '', urgent: false };
}
const badge = (text, cls = '') => h('span', `badge label ${cls}`, text);
const chip = (text, on, click, extra = {}) => h('button', { class: `chip label ${extra.cls ?? ''}`, type: 'button', 'aria-pressed': on == null ? null : String(on), 'data-k': `chip-${extra.k ?? text}`, onclick: click }, extra.icon && icon(extra.icon), text);
const ibtn = (name, label, click, key, cls = '') => h('button', { class: `ibtn ${cls}`, type: 'button', 'aria-label': label, title: label, 'data-k': key, onclick: (e) => { e.stopPropagation(); click(); } }, icon(name));

/* ---- 서버 */
async function api(path, body, type = 'application/json') {
  let r;
  try { r = await fetch(`/api/${path}`, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': type }, body: type === PPTX ? body : JSON.stringify(body) }); }
  catch { throw new Error('앱과 연결이 끊겼습니다. start.bat을 다시 실행한 뒤 새로 고쳐 주세요.'); }
  const data = await r.json();
  if (!r.ok) throw new Error(data.error);
  return data;
}
async function load() { S = await api(`state?week=${week}`); render(); }
let busy = false;
/* 서버에 반영하고 다시 그린다. 실패하면 null을 돌려준다 */
async function act(path, body, message) {
  if (busy) return null;
  busy = true;
  try {
    const r = await api(path, body);
    await load();
    if (message) toast(typeof message === 'function' ? message(r) : message);
    return r;
  } catch (e) { fail(e); return null; } finally { busy = false; }
}
let timer;
function toast(text, { error, actions = [] } = {}) {
  clearTimeout(timer);
  const box = $('#toast');
  const close = () => { if (box.matches(':popover-open')) box.hidePopover(); box.replaceChildren(); };
  close();
  box.popover = 'manual';  // 열린 대화 상자보다 위에 보이게 한다
  box.replaceChildren(h('div', `toast ${error ? 'error' : ''}`, icon(error ? 'error' : 'check_circle'), h('span', {}, text),
    actions.map(([label, fn]) => h('button', { onclick: fn }, label)), (error || actions.length > 0) && h('button', { 'aria-label': '메시지 닫기', onclick: close }, icon('close'))));
  box.showPopover();
  if (!error && !actions.length) timer = setTimeout(close, 3200);
}
const fail = (e) => toast(e.message, { error: true });
const go = (n) => { week = addDays(S.week.start, n); plannerNext = false; mailShown = MAIL_PAGE; load().catch(fail); };

/* ---- 화면 */
function render() {
  const key = document.activeElement?.dataset?.k;
  const at = scrollY;  // 다시 그려도 보던 위치를 유지한다
  $('#app').replaceChildren(header(), kpis(), goalPanels(), planner(), h('div', 'work', resultPanel(), planPanel(), mailPanel()));
  scrollTo(0, at);
  if (key) document.querySelector(`#app [data-k="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
}
function header() {
  return h('header', 'page',
    h('div', { class: 'row' }, h('div', 'logo', icon('view_column_2')), h('div', {}, h('div', 'label muted eyebrow', '주간 업무 실적 · 계획', S.settings.demo_today && ' (가상 데이터)'), h('h1', 'display', `${S.week.label} PDCA`))),
    h('div', 'row wrap', !isCurrent() && h('button', { class: 'chip label accent big', onclick: () => { week = ''; plannerNext = false; load().catch(fail); } }, '이번 주로'),
      h('div', 'weeknav', h('button', { class: 'round', 'aria-label': '이전 주차 보기', 'data-k': 'prev', onclick: () => go(-7) }, icon('chevron_left')),
        h('span', 'mono', `${dot(S.week.start)} – ${dot(addDays(S.week.start, 6))} (${S.week.ww})`),
        h('button', { class: 'round', 'aria-label': '다음 주차 보기', 'data-k': 'next', onclick: () => go(7) }, icon('chevron_right'))),
      h('button', { class: 'cta', id: 'ppt', 'data-k': 'ppt', onclick: () => pptModal(0) }, icon('slideshow'), 'PPT로 만들기'),
      h('button', { class: 'round low', 'aria-label': '설정', title: '설정', 'data-k': 'settings', onclick: settingsModal }, icon('settings'))));
}
/* 이월한 업무는 이번 주 숫자에 '이월'로 따로 센다 */
function counts(list) {
  const n = (s) => list.filter((t) => t.status === s).length;
  return [[n('doing'), '진행중', 'ochre'], [n('done'), '완료', 'teal'], [n('todo'), '예정', 'muted'], [n('carried'), '이월', 'muted']].filter(([c], i) => i < 2 || c);
}
const countText = (list) => counts(list).map(([c, name]) => `${c}개 ${name}`).join(', ');
const goals = (list) => list.filter((t) => t.priority && t.status !== 'dropped');
const weekNames = () => isCurrent() ? ['이번 주', '차주'] : [S.week.ww, S.next.ww];
function kpis() {
  const cell = (name, list) => h('div', 'row between wrap', h('h2', 'title', `${name} 과제`), h('div', 'counts', counts(list).map(([c, label, tone]) => h('span', tone, h('span', 'mono', c), `개 ${label}`))));
  const [now, next] = weekNames();
  return h('section', { class: 'panel kpis', 'aria-label': '과제 현황' }, cell(now, results()), cell(next, plans()));
}
function goalPanels() {
  const box = (title, kind, list, cls, where) => h('section', { class: 'panel', 'aria-label': title }, h('div', `row tight ${cls}`, icon('flag'), h('h2', 'label', `${title}${list.length ? ` ${list.length}` : ''}`)),
    list.length ? h('ul', 'goals', list.map((t) => { const u = urgency(t); return h('li', 'row between', h('button', { class: `min0 ${t.status === 'done' ? 'struck' : ''}`, 'data-k': `goal-${t.id}`, onclick: () => taskModal(kind, t) }, t.title),
      h('div', 'row tight stay', u && t.status !== 'carried' && badge(u.text, u.cls), badge(STATUS[t.status], t.status))); })) : h('p', 'sm muted', `아래 ${where} 카드에 마우스를 올리고 깃발을 눌러 선정해 주세요.`));
  const [now, next] = weekNames();
  return h('div', 'notes', box(`${now} 핵심 목표`, 'result', goals(results()), 'teal', '업무 실적'), box(`${next} 최우선 목표`, 'plan', goals(plans()), 'ochre', '업무 계획'));
}
const flag = (t, place) => h('button', { class: 'ibtn flag', type: 'button', 'aria-pressed': String(!!t.priority), 'aria-label': `${t.title} 핵심 목표로 선정`, title: t.priority ? '핵심 목표에서 빼기' : '핵심 목표로 선정', 'data-k': `flag-${t.id}`,
  onclick: (e) => { e.stopPropagation(); act('task/update', { id: t.id, priority: t.priority ? 0 : 1 }, t.priority ? '핵심 목표에서 뺐습니다.' : `${place}에 올렸습니다.`); } }, icon('flag'));
function planner() {
  const start = plannerNext ? S.next.start : S.week.start, end = addDays(start, 6);
  const all = [...results(), ...S.next.tasks].filter((t) => t.status !== 'dropped' && t.due >= start && t.due <= end);
  const done = all.filter((t) => t.status === 'done').length;
  const shown = all.filter((t) => !(hideDone && t.status === 'done') && !(urgentOnly && !urgency(t)?.urgent));
  const range = (s) => `(${dot(s)}–${dot(addDays(s, 6))})`;
  const move = (due, t) => { if (t.due !== due) act('task/update', { id: t.id, due }, `마감일을 옮겼습니다. ${dot(due)}(${dayName(due)})`); };
  const card = (t) => {
    const u = urgency(t), isDone = t.status === 'done', moved = t.status === 'carried';
    return h('div', { class: 'pcard', draggable: String(!moved), ondragstart: (e) => { e.dataTransfer.setData('text/plain', String(t.id)); e.dataTransfer.effectAllowed = 'move'; } },
      // 완료 버튼은 상태 표시 오른쪽에 두어, 숨어 있을 때 왼쪽이 비어 보이지 않게 한다
      h('div', 'row between tight', isDone ? badge('완료', 'done') : moved ? badge('이월', 'carried') : badge(u.text, u.cls),
        !moved && h('button', { class: `tick act ${isDone ? 'on' : ''}`, title: isDone ? '완료 해제' : '완료 처리', 'aria-label': `${t.title} ${isDone ? '완료 해제' : '완료 처리'}`, 'data-k': `tick-${t.id}`,
          onclick: () => act('task/update', { id: t.id, status: isDone ? 'doing' : 'done' }, isDone ? '진행중으로 되돌렸습니다.' : '완료 처리했습니다.') }, icon(isDone ? 'check_circle' : 'radio_button_unchecked'))),
      h('button', { class: `open label ${isDone ? 'struck' : ''}`, 'data-k': `open-${t.id}`, onclick: () => taskModal(t.week === S.week.start ? 'result' : 'plan', t) }, t.title),
      h('div', 'row between tight wrap when', h('span', 'mono label muted date', span(t, '–')), !moved && !isDone && h('div', 'row tight act', [-1, 1].map((n) => h('button', { class: 'shift mono label', 'aria-label': `${t.title} 마감일 하루 ${n < 0 ? '당기기' : '미루기'}`, 'data-k': `shift${n}-${t.id}`, onclick: () => move(addDays(t.due, n), t) }, n < 0 ? '-1일' : '+1일')))));
  };
  return h('section', { class: 'panel week', 'aria-labelledby': 'h-plan' },
    h('div', 'row between wrap', h('div', 'row wrap', icon('calendar_month'), h('h2', { class: 'headline', id: 'h-plan' }, '업무 일정표 · 플래너'), h('span', 'count mono label', shown.length),
      h('span', 'badge late mono label now-badge', `오늘 ${dot(S.today)}(${dayName(S.today)})`)),
    h('div', { class: 'row tight wrap', role: 'group', 'aria-label': '일정 필터' }, h('div', 'switch', chip(['금주 ', S.week.ww, h('span', 'range', range(S.week.start))], !plannerNext, () => { plannerNext = false; render(); }, { k: 'w0' }), chip(['차주 ', S.next.ww, h('span', 'range', range(S.next.start))], plannerNext, () => { plannerNext = true; render(); }, { k: 'w1' })),
      chip(hideDone ? `완료 ${done ? `${done}건 ` : ''}숨김` : '완료 포함', hideDone, () => { hideDone = !hideDone; render(); }, { k: 'done', icon: hideDone ? 'visibility_off' : 'visibility' }),
      chip('시급·지연만', urgentOnly, () => { urgentOnly = !urgentOnly; render(); }, { icon: 'priority_high' }))),
    h('div', 'planner', Array.from({ length: 7 }, (_, i) => {
      const iso = addDays(start, i), today = iso === S.today, list = shown.filter((t) => t.due === iso);
      const el = h('div', { class: `day ${today ? 'today' : ''}`, ondragover: (e) => { e.preventDefault(); el.classList.add('drop'); }, ondragleave: () => el.classList.remove('drop'),
        ondrop: (e) => { e.preventDefault(); el.classList.remove('drop'); const t = all.find((x) => String(x.id) === e.dataTransfer.getData('text/plain')); if (t) move(iso, t); } },
      h('div', 'row between tight', h('span', 'mono label muted', `${DAYS[i]} ${dot(iso)}`), today && h('span', 'now label', '오늘')), h('div', 'cards', list.length ? list.map(card) : h('span', 'sm muted', '—')));
      return el;
    })));
}
const ORIGIN = { new: '신규 업무', carry: '지난주에서 이월' };
const dates = (t) => h('span', 'mono label muted', span(t), t.first_due && t.first_due !== t.due && ` (당초 ${dot(t.first_due)})`, ORIGIN[t.origin] && ` · ${ORIGIN[t.origin]}`);
const panel = (id, title, count, add, ...kids) => h('section', { class: 'panel', 'aria-labelledby': id }, h('div', 'row between wrap', h('div', 'row', h('h2', { class: 'headline', id }, title), h('span', 'count mono label', count)), add), ...kids);
function resultPanel() {
  const match = { all: () => true, done: (t) => t.status === 'done', doing: (t) => t.status === 'doing', todo: (t) => t.status === 'todo', carried: (t) => t.status === 'carried' };
  const list = results().filter(match[filter]);
  return panel('h-res', isCurrent() ? '이번 주 업무 실적' : '업무 실적', list.length, chip('실적 추가', null, () => taskModal('result'), { icon: 'add', cls: 'accent big' }),
    h('div', { class: 'row tight wrap', role: 'group', 'aria-label': '실적 상태 필터' }, Object.entries({ all: '전체', done: '완료', doing: '진행중', todo: '예정', carried: '이월' }).map(([k, v]) => chip(v, filter === k, () => { filter = k; render(); }, { k: `f-${k}` }))),
    h('div', 'list', list.length ? list.map(resultCard) : h('p', 'card empty', filter === 'all' ? '아직 적은 업무가 없습니다. ‘실적 추가’로 이번 주에 한 일을 남겨 주세요.' : '해당하는 업무가 없습니다.')));
}
function resultCard(t) {
  const u = urgency(t), show = opened.has(t.id), toggle = () => { if (show) opened.delete(t.id); else opened.add(t.id); render(); };
  const carry = (isOpen(t) && h('button', { class: 'carry label', 'data-k': `carry-${t.id}`, onclick: (e) => { e.stopPropagation(); act('task/update', { id: t.id, status: 'carried' }, '차주 계획으로 이월했습니다.'); } }, icon('arrow_forward'), '차주로 이월')) || (t.status === 'carried' && h('button', { class: 'carry moved label', title: '누르면 이월을 취소합니다', 'aria-label': `${t.title} 이월 취소`, 'data-k': `carry-${t.id}`, onclick: (e) => { e.stopPropagation(); act('task/update', { id: t.id, status: 'doing' }, '이월을 취소했습니다.'); } }, icon('check'), '차주 계획에 추가됨'));
  return h('article', { class: 'card click', onclick: toggle },
    h('div', 'row between top', h('div', 'row min0', t.category && badge(t.category), h('h3', 'title', h('button', { 'aria-expanded': String(show), 'data-k': `r-${t.id}` }, t.title))),
      h('div', 'row tight stay', h('div', 'tools', t.status !== 'dropped' && flag(t, '이번 주 핵심 목표'), ibtn('edit', `${t.title} 수정`, () => taskModal('result', t), `edit-${t.id}`), ibtn('close', `${t.title} 삭제`, () => removeModal(t), `del-${t.id}`, 'x')), badge(STATUS[t.status], t.status))),
    h('div', 'row between wrap', dates(t), h('div', 'row tight wrap', u && badge(u.text, u.cls), carry)),
    (t.result || t.reason) && h('p', 'sm muted', t.result || `변경 사유: ${t.reason}`),
    show && h('div', { class: 'more sm', onclick: (e) => e.stopPropagation() }, t.check_note && h('p', {}, h('strong', 'teal', 'Check: '), t.check_note), t.action_note && h('p', {}, h('strong', 'ochre', 'Action: '), t.action_note),
      t.reason && t.result && h('p', {}, h('strong', {}, '변경 사유: '), t.reason), h('p', 'muted', `진척률 ${t.progress}%`)));
}
function planPanel() {
  const list = plans();
  return panel('h-next', isCurrent() ? '다음 주 업무 계획' : '그다음 주 업무 계획', list.length, chip('계획 추가', null, () => taskModal('plan'), { icon: 'add', cls: 'accent big' }),
    h('p', 'sm muted hint', '왼쪽 실적의 미완료 항목을 클릭 한 번으로 넘길 수 있고, 깃발을 누르면 위의 차주 최우선 목표에 올라갑니다.'),
    h('div', 'list', list.length ? list.map((t) => {
      const u = urgency(t);
      return h('article', 'card', h('div', 'row between top', h('div', 'row min0', h('h3', 'title', t.title)),
        h('div', 'row tight stay', h('div', 'tools', flag(t, '차주 최우선 목표'), ibtn('edit', `${t.title} 수정`, () => taskModal('plan', t), `edit-${t.id}`), ibtn('close', `${t.title} 삭제`, () => removeModal(t), `del-${t.id}`, 'x')), t.category && badge(t.category))),
      h('div', 'row between wrap', dates(t), t.status === 'done' ? badge('완료', 'done') : u && badge(u.text, u.cls)), t.detail && h('p', 'sm muted', t.detail));
    }) : h('p', 'card empty', '아직 계획이 없습니다. ‘계획 추가’를 누르거나 아래 메일에서 넣어 주세요.')));
}

/* ---- 메일 */
const person = (c) => (c.direction === 'sent' ? c.recipient : c.sender).replace(/\s*<.*>/, '');
function mailPanel() {
  const end = addDays(S.week.start, 6), inWeek = (c) => c.at.slice(0, 10) >= S.week.start && c.at.slice(0, 10) <= end;
  const live = S.candidates.filter((c) => (c.state === 'pending' && (inWeek(c) || isCurrent())) || (c.state === 'accepted' && inWeek(c)));
  const other = S.candidates.filter((c) => ['dismissed', 'ignored', 'merged'].includes(c.state) && inWeek(c));
  const list = mailFilter === 'other' ? other : live.filter((c) => mailFilter === 'all' || c.kind === mailFilter);
  const waiting = list.filter((c) => c.state === 'pending');
  const f = (k, text) => chip(text, mailFilter === k, () => { mailFilter = k; mailShown = MAIL_PAGE; render(); }, { k: `m-${k}` });
  return h('section', { class: 'panel', 'aria-labelledby': 'h-mail' },
    h('div', 'row between wrap', h('div', 'row', icon('mail'), h('h2', { class: 'headline', id: 'h-mail' }, '메일에서 찾은 실적 · 계획'), h('span', 'count mono label', list.length)),
      h('div', 'row tight wrap', chip('메일 가져오기', null, () => act('mail/fetch', {}, (r) => r.count ? `새 메일에서 ${r.count}건을 찾았습니다.` : '새로 온 메일이 없습니다.'), { icon: 'refresh', cls: 'accent' }),
        waiting.length > 0 && chip(`${waiting.length}건 모두 넣기`, null, () => act('mail/accept-all', { ids: waiting.map((c) => c.id) }, (r) => `메일 항목 ${r.count}건을 반영했습니다.`), { k: 'all-mails', icon: 'done_all', cls: 'accent' }))),
    h('div', { class: 'row tight wrap', role: 'group', 'aria-label': '메일 필터' }, f('all', '전체'), f('actual', '금주 실적'), f('plan', '차주 계획'), f('other', `걸러낸 메일 ${other.length}`)),
    list.length ? h('div', 'list mails', list.slice(0, mailShown).map(mailCard), list.length > mailShown && h('button', { class: 'chip label accent more-mails', type: 'button', 'data-k': 'more-mails', onclick: () => { mailShown += MAIL_PAGE; render(); } }, `메일 더 보기 (${list.length - mailShown}건 남음)`)) : h('p', 'card empty', mailFilter === 'other' ? '걸러낸 메일이 없습니다.' : '확인할 메일이 없습니다. 메일을 가져오면 요청받은 일과 처리한 일을 여기에 모아 둡니다.'));
}
function mailCard(c) {
  const key = `m${c.id}`, show = opened.has(key), added = c.state === 'accepted', live = c.state === 'pending', actual = c.kind === 'actual';
  const toggle = () => { if (show) opened.delete(key); else opened.add(key); render(); };
  const task = c.task_id && [...S.week.tasks, ...S.next.tasks, ...S.this.tasks].find((t) => t.id === c.task_id);
  const thisWeek = c.week === S.this.start;
  const other = { dismissed: '제외함', merged: '답장을 보내 처리됨', ignored: c.why }[c.state];
  const kind = other ? badge(c.state === 'ignored' ? '업무 아님' : '걸러냄') : badge(actual ? '금주 실적' : thisWeek ? '금주 업무' : '차주 계획', actual ? 'done' : 'doing');
  const f = {};
  const fields = live && !(c.kind === 'plan' && c.task_id) && (actual
    ? h('label', 'field', h('span', 'label muted', '반영할 업무'), f.task_id = h('select', {}, h('option', { value: '' }, '신규 업무로 추가'), (c.week === S.week.start ? S.week.tasks : S.this.tasks).map((t) => h('option', { value: t.id, selected: t.id === c.task_id }, t.title))))
    : h('div', 'form', h('div', 'pair', h('label', 'field', h('span', 'label muted', '넣을 주'), f.week = h('select', {}, [[S.this.start, '이번 주'], [addDays(S.this.start, 7), '다음 주']].map(([v, l]) => h('option', { value: v, selected: v === c.week }, l)))),
      h('label', 'field', h('span', 'label muted', '종료일'), f.due = h('input', { type: 'date', value: c.due ?? '' })))));
  const accept = () => act('mail/accept', { id: c.id, ...Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value || null])) }, actual ? '실적에 넣었습니다.' : '계획에 넣었습니다.');
  const button = other ? h('button', { class: 'put added label', 'data-k': key + 'b', onclick: (e) => { e.stopPropagation(); act('mail/state', { id: c.id, state: 'pending' }, '확인할 메일로 옮겼습니다.'); } }, c.state === 'ignored' ? '업무로 보기' : '되돌리기')
    : h('button', { class: `put label ${added ? 'added' : ''}`, 'data-k': key + 'b', onclick: (e) => { e.stopPropagation(); if (added) act('mail/undo', { id: c.id }, '넣은 항목을 뺐습니다.'); else accept(); } }, icon(added ? 'remove' : 'add'), added ? '빼기' : '넣기');
  const effect = other ?? (added ? '반영했습니다. ‘빼기’를 누르면 되돌립니다.' : c.status === 'dropped' ? `계획에 넣은 ‘${task?.title ?? c.title}’을(를) 취소로 바꿈` : !actual && task ? `계획에 넣은 ‘${task.title}’의 마감일을 바꿈` : actual ? (task ? `기존 업무 ‘${task.title}’에 ${c.status === 'done' ? '완료로' : '진행중으로'} 반영` : `신규 업무(${STATUS[c.status]})로 추가`) : c.due ? `${dot(c.due)}(${dayName(c.due)}) 마감` : '마감일 없음');
  return h('article', { class: 'card click', onclick: toggle },
    h('div', 'row between', h('div', 'row tight min0', kind, h('span', { class: 'label muted ellipsis', title: c.subject }, `${c.subject} · ${person(c)}`)),
      h('div', 'row tight stay', live && ibtn('block', `${c.title} 제외`, () => act('mail/state', { id: c.id, state: 'dismissed' }, '제외했습니다. ‘걸러낸 메일’에서 되돌릴 수 있습니다.'), key + 'x', 'x'), button)),
    h('h3', 'title', h('button', { 'aria-expanded': String(show), 'data-k': key }, c.title || c.subject)),
    c.summary && h('p', 'sm muted', c.summary),
    h('div', 'row tight wrap', c.purpose && badge(c.purpose), c.category && badge(c.category), live && !c.sure && badge('확인 필요', 'late'), h('span', 'label muted', effect)),
    show && h('div', { class: 'more sm', onclick: (e) => e.stopPropagation() }, fields, h('p', 'label muted', `${person(c)}${c.direction === 'sent' ? '에게 보냄' : '에게서 받음'} · ${dot(c.at.slice(0, 10))} ${c.at.slice(11, 16)}`), h('p', 'body', c.body), h('p', 'label muted', `분류 근거: ${c.why}`)));
}

/* ---- 대화 상자 */
function modal(title, content, { wide, head } = {}) {
  const d = $('#modal');
  d.className = wide ? 'wide' : '';
  d.replaceChildren(h('div', 'form', h('div', 'row between', h('div', 'row wrap', wide && icon('slideshow'), h('h2', { class: 'headline', id: 'modal-title' }, title), head), h('button', { class: 'round low', type: 'button', 'aria-label': '닫기', onclick: () => d.close() }, icon('close'))), content));
  if (!d.open) d.showModal();
  return d;
}
const closeModal = () => $('#modal').close();
const pill = (text, click, cls = '', ic) => h('button', { class: `pill label ${cls}`, type: click ? 'button' : 'submit', onclick: click }, ic && icon(ic), text);
const field = (label, el, cls = '') => h('label', 'field', h('span', `label ${cls || 'muted'}`, label), el);
const input = (value, props = {}) => h('input', { type: 'text', value: value ?? '', maxlength: 500, ...props });
const form = (save, ...kids) => h('form', { class: 'form', onsubmit: (e) => { e.preventDefault(); save(); } }, ...kids, h('div', 'row end', pill('취소', closeModal), pill('저장하기', null, 'main')));
const values = (f) => Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));

function taskModal(kind, t) {
  const f = {}, isResult = kind === 'result', w = isResult ? S.week : S.next;
  const inWeek = S.today >= w.start && S.today <= addDays(w.start, 6), base = inWeek ? S.today : w.start;
  const names = { ...STATUS }; if (!t) { delete names.carried; delete names.dropped; }
  const cats = [...new Set([...results(), ...S.next.tasks].map((x) => x.category).filter(Boolean))];
  const save = async () => {
    const body = values(f);
    if (body.progress === '') delete body.progress;
    const ok = await act(t ? 'task/update' : 'task/add', t ? { id: t.id, ...body } : { week: w.start, ...body }, '저장했습니다.');
    if (ok) closeModal();
  };
  modal(`${isResult ? '실적' : '계획'} ${t ? '수정' : '추가'}`, form(save,
    h('div', 'pair', field('카테고리', f.category = input(t?.category, { list: 'cats', placeholder: '예: 평가, 패널, 특허' })), field('진행 상태', f.status = h('select', {}, Object.entries(names).map(([k, v]) => h('option', { value: k, selected: k === (t?.status ?? (isResult ? 'done' : 'todo')) }, v))))),
    h('datalist', { id: 'cats' }, cats.map((c) => h('option', { value: c }))),
    field('업무 제목', f.title = input(t?.title, { required: true, maxlength: 200, placeholder: '업무 내용을 입력하세요' })),
    h('div', 'pair', field('시작일', f.start = h('input', { type: 'date', class: 'mono', value: t ? t.start ?? '' : base })), field('종료일', f.due = h('input', { type: 'date', class: 'mono', value: t ? t.due ?? '' : isResult ? base : addDays(base, 2) }))),
    isResult ? field('간단한 결과 내용', f.result = h('textarea', { rows: 2, maxlength: 500, value: t?.result ?? '', placeholder: '핵심 수치 또는 실행 메모' })) : field('실행 메모', f.detail = h('textarea', { rows: 2, maxlength: 500, value: t?.detail ?? '', placeholder: '무엇을 어떻게 할지 적어 주세요' })),
    isResult && [h('div', 'pair', field('Check (배움·원인)', f.check_note = input(t?.check_note, { placeholder: '예: 고정 패턴에서 휘도 저하가 큼' }), 'teal'), field('Action (다음 조치)', f.action_note = input(t?.action_note, { placeholder: '예: 저감 조건을 추가해 재평가' }), 'ochre')),
      h('div', 'pair', field('진척률 (%)', f.progress = input(t?.progress, { type: 'number', min: 0, max: 100, placeholder: '완료하면 100으로 저장됩니다' })), field('변경 사유', f.reason = input(t?.reason, { placeholder: '예: 시제품 입고 지연' })))]));
  f.title.focus();
}
function confirmModal(title, text, label, run) {
  modal(title, [h('p', {}, text), h('div', 'row end', pill('취소', closeModal), pill(label, () => { closeModal(); run(); }, 'danger'))]);
}
const removeModal = (t) => confirmModal('업무를 삭제할까요?', `‘${t.title}’을(를) 삭제하면 되돌릴 수 없습니다. 하지 않기로 한 업무라면 수정에서 상태를 ‘취소’로 바꿔 기록을 남길 수 있습니다.`, '삭제', () => act('task/delete', { id: t.id }, '삭제했습니다.'));

/* ---- PPT 미리보기 */
function slides() {
  const cell = (...k) => h('div', 'cell', ...k), goalList = (list) => goals(list).length ? goals(list).map((t) => h('p', 'sm', `${t.title} (${STATUS[t.status]})`)) : h('p', 'sm muted', '선정한 핵심 목표가 없습니다');
  const urgent = [...results(), ...plans().filter((t) => !t.carried_from)].filter((t) => (isOpen(t) || t.status === 'carried') && urgency(t)?.urgent);
  const none = (text) => cell(h('p', 'muted', text));
  return [
    ['1. 요약', `${S.week.label} PDCA (${S.week.ww})`, `SLIDE 01 · ${dot(S.week.start)} – ${dot(addDays(S.week.start, 6))}`, [
      h('div', 'halves', cell(h('span', 'label teal', '이번 주 과제'), h('p', 'title', countText(results()))), cell(h('span', 'label ochre', '차주 과제'), h('p', 'title', countText(plans())))),
      h('div', 'halves', cell(h('span', 'label teal', '이번 주 핵심 목표'), goalList(results())), cell(h('span', 'label ochre', '차주 최우선 목표'), goalList(plans())))]],
    ['2. 금주 실적', '이번 주 업무 실적', `SLIDE 02 · DO & CHECK (${results().length}건)`, results().map((t) => cell(h('div', 'row between wrap', h('span', 'title', t.title), h('div', 'row', h('span', 'mono label muted', span(t, '–')), badge(STATUS[t.status], t.status))), h('p', 'sm muted', t.result || '-')))],
    ['3. 차주 계획', '다음 주 업무 계획', `SLIDE 03 · PLAN & ACTION (${plans().length}건)`, plans().map((t) => cell(h('div', 'row between wrap', h('span', 'title', t.title), h('div', 'row', t.priority ? badge('핵심', 'soon') : '', h('span', 'mono label muted', span(t, '–')))), h('p', 'sm muted', t.detail || '-')))],
    ['4. 일정·지연', '시급 · 지연 업무 현황', `SLIDE 04 · SCHEDULE & URGENCY (오늘 ${dot(S.today)})`, urgent.map((t) => cell(h('div', 'row between wrap', h('span', 'title', t.title), h('div', 'row', h('span', 'mono label muted', `마감 ${dot(t.due)}`), badge(urgency(t).text, urgency(t).cls)))))],
  ].map(([tab, title, eyebrow, body]) => ({ tab, title, eyebrow, body: body.length ? body : none(tab[0] === '4' ? '지연되거나 마감이 임박한 업무가 없습니다.' : '해당 업무가 없습니다.') }));
}
function pptModal(i) {
  const all = slides(), cur = all[i], waiting = isCurrent() ? S.candidates.filter((c) => c.state === 'pending').length : 0, left = results().filter(isOpen).length;
  const make = async () => {
    const r = await act('export', { week: S.week.start });
    if (!r) return;
    closeModal();
    toast(`${r.file} (${r.slides}장)을 만들었습니다.`, { actions: S.web ? [['내려받기', () => openFile(r.file)]] : [['열기', () => openFile(r.file)], ['폴더', () => openFile()]] });
  };
  const copy = async () => {
    const names = (list) => goals(list).map((t) => t.title).join(', ') || '없음', bullets = (list, key) => list.map((t) => `• ${key === 'result' ? `[${STATUS[t.status]}] ` : t.priority ? '[핵심] ' : ''}${t.title} (${span(t, '–')}) ${t[key] || ''}`.trim());
    try {
      await navigator.clipboard.writeText([`[슬라이드 1] ${S.week.label} PDCA (${S.week.ww})`, `- 이번 주 과제: ${countText(results())}`, `- 차주 과제: ${countText(plans())}`, `- 이번 주 핵심 목표: ${names(results())}`, `- 차주 최우선 목표: ${names(plans())}`, '', '[슬라이드 2] 이번 주 업무 실적', ...bullets(results(), 'result'), '', '[슬라이드 3] 다음 주 업무 계획', ...bullets(plans(), 'detail')].join('\n'));
      toast('슬라이드 개요를 복사했습니다.');
    } catch { fail(new Error('복사하지 못했습니다. 브라우저의 클립보드 권한을 확인해 주세요.')); }
  };
  modal('주간 PDCA PPT 미리보기', [
    h('div', { class: 'row tight wrap', role: 'group', 'aria-label': '슬라이드 선택' }, all.map((s, n) => h('button', { class: 'chip label', type: 'button', 'aria-pressed': String(n === i), onclick: () => pptModal(n) }, s.tab))),
    h('div', 'stage', h('div', {}, h('div', 'mono label ochre', cur.eyebrow), h('h3', 'big', cur.title)), cur.body),
    h('p', 'sm muted', S.custom_template ? '올려 주신 회사 양식으로 저장합니다. 실제 모양은 양식을 따릅니다.' : 'PPT에는 목록이 표로 들어가며, 업무가 많으면 장수가 늘어납니다.',
      left > 0 && ` 끝나지 않은 업무 ${left}건은 지금 상태 그대로 들어갑니다.`, waiting > 0 && ` 아직 넣지 않은 메일 ${waiting}건은 빠집니다.`),
    h('div', 'row between wrap', h('div', 'row tight', pill('이전', () => pptModal(Math.max(0, i - 1)), '', 'chevron_left'), pill('다음', () => pptModal(Math.min(3, i + 1)), '', 'chevron_right')),
      h('div', 'row tight wrap', left > 0 && pill(`미완료 ${left}건 이월`, async () => { if (await act('week/carry', { week: S.week.start }, (r) => `${r.count}건을 차주 계획으로 이월했습니다.`)) pptModal(i); }, '', 'arrow_forward'), pill('개요 복사', copy, '', 'content_copy'), pill('PPT 파일 만들기', make, 'main', 'download'))),
  ], { wide: true, head: h('span', 'count mono label', `${i + 1} / 4`) });
}
const openFile = (file) => api('open', file ? { file } : {}).catch(fail);

/* ---- 설정 */
function settingsModal() {
  const s = S.settings, f = {};
  const time = (k) => f[k] = h('input', { type: 'time', required: true, value: s[k] });
  const on = h('input', { type: 'checkbox', checked: s.notify_on === '1' }), base = h('input', { type: 'date', value: s.demo_today, 'aria-label': '기준일' });
  const test = (slot) => act('notify/test', { slot }, '알림을 보냈습니다. 화면 오른쪽 아래를 확인해 주세요.');
  const file = h('input', { type: 'file', accept: '.pptx', 'aria-label': '회사 PPT 양식 올리기', onchange: async () => {
    if (!file.files[0]) return;
    try { const r = await api('template', file.files[0], PPTX); await load(); settingsModal(); toast(r.unknown.length ? `양식을 바꿨습니다. 알 수 없는 표시는 빈칸이 됩니다: ${r.unknown.join(', ')}` : '양식을 바꿨습니다.'); } catch (e) { file.value = ''; fail(e); }
  } });
  const reset = (demo) => confirmModal(demo ? '가상 데이터로 다시 시작할까요?' : '모두 비우고 실제로 사용할까요?', '지금까지 입력한 업무와 메일 후보가 모두 지워집니다. 만든 PPT 파일은 남습니다.', demo ? '지우고 다시 시작' : '모두 비우기',
    () => { week = ''; opened.clear(); act('reset', { demo }, demo ? '가상 데이터를 새로 넣었습니다.' : '비웠습니다. 이번 주 업무부터 적어 주세요.'); });
  modal('설정', [
    h('form', { class: 'group', onsubmit: (e) => { e.preventDefault(); act('settings', { ...values(f), notify_on: on.checked ? '1' : '0' }, '설정을 저장했습니다.'); } }, h('h3', 'title', S.web ? '작성자' : '작성자와 알림'),
      field('내 메일 주소 (여러 개면 쉼표로 구분)', f.me = input(s.me, { placeholder: 'name@company.com' })),
      h('div', 'pair', field('부서', f.dept = input(s.dept, { required: true })), field('이름', f.name = input(s.name, { required: true }))), !S.web && h('div', 'pair', field('아침 계획 알림', time('morning')), field('퇴근 전 실적 알림', time('evening'))),
      !S.web && h('label', 'row sm', on, '평일에 Windows 알림 받기'), s.notify_error && h('p', 'sm muted', `최근 알림 실패: ${s.notify_error} 대신 앱 화면을 띄웠습니다.`),
      h('div', 'row tight wrap', pill('설정 저장', null, 'main'), !S.web && [pill('아침 알림 시험', () => test('morning')), pill('퇴근 전 알림 시험', () => test('evening'))])),
    h('div', 'group', h('h3', 'title', 'PPT 양식'), h('p', 'sm muted', S.custom_template ? '올려 주신 양식을 쓰고 있습니다.' : '기본 양식을 쓰고 있습니다. 회사 양식의 칸에 {{실적.업무}} 같은 표시를 적어 올리면 그대로 채웁니다. 표시 목록은 README에 있습니다.'), file,
      S.custom_template && h('div', 'row', pill('기본 양식으로 되돌리기', async () => { if (await act('template/reset', {}, '기본 양식으로 되돌렸습니다.')) settingsModal(); }))),
    h('div', 'group', h('div', 'row between', h('h3', 'title', '만든 PPT'), !S.web && pill('폴더 열기', () => openFile(), '', 'folder_open')), S.files.length ? S.files.map((n) => h('div', 'row between sm', h('span', 'min0', n), ibtn(S.web ? 'download' : 'open_in_new', `${n} ${S.web ? '내려받기' : '열기'}`, () => openFile(n)))) : h('p', 'sm muted', '아직 만든 PPT가 없습니다.')),
    h('div', 'group', h('h3', 'title', '데이터'), s.demo_today ? [h('p', 'sm muted', '가상 데이터로 체험 중입니다. 기준일을 바꾸고 메일을 가져오면 그날까지의 가상 메일이 들어옵니다.'),
      h('div', 'row', base, pill('기준일 바꾸기', () => { if (base.value) { week = ''; act('settings', { demo_today: base.value }, '기준일을 바꿨습니다.'); } }, 'stay'))] : h('p', 'sm muted', '실제 날짜로 사용 중입니다.'),
      h('div', 'row tight wrap', pill('가상 데이터로 다시 시작', () => reset(true)), pill('모두 비우고 실제로 사용', () => reset(false))),
      h('p', 'label muted', S.web ? '이 브라우저에만 저장됩니다. 인터넷 사용 기록과 사이트 데이터를 지우면 업무도 지워집니다.' : `저장 위치: ${S.home}`), h('p', 'label muted', `앱 ${S.version}, 메일 분류 기준 ${S.rules_version}`)),
  ]);
}
/* 처음 쓰는 사람에게 작성자 정보를 받는다 */
function startModal() {
  const s = S.settings, f = { dept: input('', { required: true, placeholder: '예: 디스플레이 선행개발팀' }), name: input('', { required: true }), me: input(s.me, { placeholder: 'name@company.com' }) };
  const begin = async (demo) => {
    if (!f.dept.form.reportValidity()) return;
    if (!await act('settings', { ...values(f), setup: '1' })) return;
    if (!demo && !await act('reset', { demo: false })) return;
    closeModal();
    toast(demo ? '가상 데이터로 둘러보세요. 설정에서 언제든 비울 수 있습니다.' : '이번 주 업무부터 적어 주세요.');
  };
  modal('주간 PDCA 시작하기', h('form', { class: 'form', onsubmit: (e) => { e.preventDefault(); begin(true); } }, h('p', 'sm muted', 'PPT에 들어갈 정보입니다. ' + (S.web ? '이 브라우저에만 저장되고 서버로 보내지 않습니다.' : '이 PC에만 저장됩니다.') + ' 나중에 설정에서 바꿀 수 있습니다.'),
    h('div', 'pair', field('부서', f.dept), field('이름', f.name)), field('내 메일 주소 (나에게 온 요청을 가려낼 때 씁니다)', f.me),
    h('div', 'row end wrap', pill('빈 상태로 시작', () => begin(false)), pill('가상 데이터로 둘러보기', null, 'main'))));
}

/* 창으로 돌아오면 날짜와 내용을 새로 읽는다. 대화 상자를 쓰는 중이면 건드리지 않는다 */
addEventListener('focus', () => { if (S && !$('#modal').open && !busy) load().catch(fail); });
load().then(() => { if (!S.settings.setup) startModal(); }).catch((e) => { $('#app').replaceChildren(h('p', 'loading', e.message)); });
