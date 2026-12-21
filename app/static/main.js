import * as v from './views.js';
import * as ui from './dialogs.js';

const root = document.querySelector('#app');
const notice = document.querySelector('#notice');
const el = (selector) => document.querySelector(selector);
const initial = () => ({
  owner: null,
  health: {},
  view: 'chat',
  articles: [],
  chats: [],
  drafts: [],
  tickets: [],
  chat: null,
  selected: null,
  sourceId: '',
  drawer: '',
  collapse: false,
  archived: false,
  search: '',
  input: '',
  busy: false,
  pending: '',
  filter: 'all',
  query: '',
  retry: null,
  currentDoc: null,
});
const s = initial();
// Tabs share a session cookie. Invalidate stale UI immediately when another tab signs in.
const sessions = 'BroadcastChannel' in window ? new BroadcastChannel('koto-session') : null;
sessions?.addEventListener('message', () => location.reload());
let noticeTimer = 0;
let activeOperation = 0;
const itemById = (key) => [...s.drafts, ...s.tickets].find((row) => row.id === key);
const turnById = (key) => s.chat?.turns.find((row) => row.id === key);
const storageKey = () => 'koto-active-' + s.owner;

function toast(text, error = false) {
  clearTimeout(noticeTimer);
  notice.textContent = text;
  notice.className = error ? 'show error' : 'show';
  if (ui.dialog.open) ui.dialog.append(notice);
  else document.body.append(notice);
  noticeTimer = setTimeout(
    () => {
      notice.className = '';
    },
    error ? 5000 : 2700,
  );
}
ui.dialog.addEventListener('close', () => document.body.append(notice));
ui.dialog.addEventListener('click', (e) => {
  const r = ui.dialog.getBoundingClientRect();
  if (
    e.target === ui.dialog &&
    (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
  )
    ui.dialog.close();
});

async function api(path, body, method = body === undefined ? 'GET' : 'POST') {
  const stream = path === '/ask/stream';
  const headers = { Accept: stream ? 'text/event-stream' : 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (s.owner && path !== '/login') headers['X-Koto-Account'] = s.owner;
  const res = await fetch(path, {
    method,
    headers,
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(195000),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw Object.assign(new Error(data.detail || '服务暂时不可用，请稍后重试。'), {
      status: res.status,
      code: data.code,
    });
  }
  return stream ? readEvents(res) : res.json();
}
async function readEvents(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const stages = {
    context: '读取会话',
    intent: '识别意图',
    model: '核验模型输出',
    order: '核验订单',
    retrieve: '检索资料',
    save: '保存会话',
  };
  let pending = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw new Error('incomplete stream');
      pending += value;
      const blocks = pending.split(/\r?\n\r?\n/);
      pending = blocks.pop();
      for (const block of blocks) {
        if (block.startsWith(':')) continue;
        const type = block.match(/^event: (.+)$/m)?.[1];
        const data = JSON.parse(block.match(/^data: (.+)$/m)[1]);
        if (type === 'error') throw Object.assign(new Error(data.detail), data);
        if (type === 'result') return data;
        if (type === 'stage' && el('#stage'))
          el('#stage').textContent = stages[data.stage] || '正在处理';
      }
    }
  } finally {
    reader.releaseLock();
  }
}
function showError(err) {
  if (err.status === 401) {
    activeOperation++;
    Object.assign(s, initial());
    localStorage.setItem('koto-logout', '1');
    ui.dialog.close();
    root.innerHTML = v.signIn(err.message);
  } else toast(err.status ? err.message : '操作未完成，请检查本地服务后重试。', true);
}
function bottom() {
  const list = el('#messages');
  if (list) list.scrollTop = list.scrollHeight;
}
function sizeComposer() {
  const input = el('#message');
  if (!input) return;
  input.rows = Math.min(5, Math.max(2, input.value.split('\n').length));
  el('#count').textContent = input.value.length >= 800 ? input.value.length + '/1000' : '';
}
function render({ scroll = true, focus = false } = {}) {
  const old = el('#messages')?.scrollTop || 0;
  const left = el('.chat-list')?.scrollTop || 0;
  root.innerHTML = v.header(s) + (s.view === 'chat' ? v.workspace(s) : v.subpage(s));
  root.setAttribute('aria-busy', 'false');
  if (s.view === 'chat') {
    sizeComposer();
    el('.chat-list').scrollTop = left;
    if (scroll) bottom();
    else el('#messages').scrollTop = old;
    if (focus && window.innerWidth > 700) el('#message').focus({ preventScroll: true });
  }
}
function drawer(name = '') {
  s.drawer = name;
  if (el('.workspace')) el('.workspace').dataset.drawer = name;
}
function reveal(turn, doc = '') {
  if (!turn) return;
  s.selected = turn.id;
  s.sourceId = doc;
  s.collapse = false;
  el('.workspace').classList.remove('collapsed');
  el('.details').innerHTML = v.details(s);
  for (const chip of document.querySelectorAll('.source-chip'))
    chip.classList.toggle('current', chip.dataset.key === turn.id);
  drawer(matchMedia('(max-width: 1100px)').matches ? 'details' : '');
  if (doc) el('.highlight')?.scrollIntoView({ block: 'nearest' });
}
async function lists() {
  const owner = s.owner;
  const [chats, work] = await Promise.all([api('/conversations'), api('/tickets')]);
  if (owner === s.owner) Object.assign(s, { chats: chats.conversations }, work);
}
function setChat(chat) {
  s.chat = chat;
  s.selected = chat?.turns.at(-1)?.id || null;
  s.sourceId = '';
  s.drawer = '';
  if (chat) {
    sessionStorage.setItem(storageKey(), chat.id);
    s.archived = chat.archived;
  } else sessionStorage.removeItem(storageKey());
}
async function openChat(id, scroll = true) {
  const op = ++activeOperation;
  const chat = id ? await api('/conversations/' + id) : null;
  if (activeOperation !== op) return;
  setChat(chat);
  Object.assign(s, { view: 'chat', input: '', pending: '' });
  if (!chat) Object.assign(s, { search: '', archived: false });
  render({ scroll, focus: !id });
}
async function hydrate(account) {
  activeOperation++;
  Object.assign(s, initial(), { owner: account, health: s.health });
  await Promise.all([
    lists(),
    api('/knowledge').then((x) => {
      s.articles = x.articles;
    }),
  ]);
  const previous = s.chats.find(
    (c) => c.id === sessionStorage.getItem(storageKey()) && !c.archived,
  );
  await openChat(previous?.id || s.chats.find((c) => !c.archived)?.id);
}
async function login(account) {
  ui.dialog.close();
  const result = await api('/login', { account });
  localStorage.removeItem('koto-logout');
  sessions?.postMessage('login');
  root.innerHTML = '';
  await hydrate(result.account);
}
async function boot() {
  try {
    s.health = await api('/health');
    const session = await api('/session').catch((err) =>
      err.status === 401 ? null : Promise.reject(err),
    );
    if (session?.account) await hydrate(session.account);
    else if (!localStorage.getItem('koto-logout') && s.health.examples) await login('u1');
    else root.innerHTML = v.signIn();
  } catch {
    root.innerHTML = v.signIn('未能连接服务。请检查服务后重新选择账号。');
  } finally {
    root.setAttribute('aria-busy', 'false');
  }
}

async function send(message) {
  if (!message.trim()) {
    el('#message')?.focus();
    toast('请先输入一条客户消息。');
    return;
  }
  if (s.busy) return;
  s.busy = true;
  s.pending = message;
  s.input = '';
  s.drawer = '';
  const id = s.chat?.id || null;
  const key = JSON.stringify([s.owner, id, message]);
  const requestId = s.retry?.key === key ? s.retry.id : crypto.randomUUID();
  s.retry = { key, id: requestId };
  render();
  try {
    const path = window.TextDecoderStream ? '/ask/stream' : '/ask';
    const row = await api(path, { message, conversation_id: id, client_id: requestId });
    await lists();
    const data = await api('/conversations/' + row.conversation_id);
    setChat(data);
    s.retry = null;
    if (row.action === 'draft') {
      s.collapse = false;
      if (window.innerWidth <= 1100) s.drawer = 'details';
    }
    if (row.retryable) toast('未能核实结果，可在回复下方重试。', true);
    s.pending = '';
    s.busy = false;
    render({ focus: !s.drawer });
  } catch (err) {
    s.input = message;
    s.pending = '';
    s.busy = false;
    if (err.status === 409 && id) setChat(await api('/conversations/' + id));
    render({ focus: true });
    throw err;
  }
}
async function processWork(item, action) {
  if (!item || s.busy) return;
  s.busy = true;
  ui.dialog.close();
  const replay = action === 'verify-ticket';
  const id = replay ? item.draft_id : item.id;
  const path = action === 'cancel' ? 'cancel' : 'confirm';
  const requestId = replay ? item.request_id : 'web-' + id;
  try {
    const row = await api(
      `/tickets/${id}/${path}`,
      path === 'cancel' ? {} : { request_id: requestId },
    );
    await lists();
    setChat(await api('/conversations/' + item.conversation_id));
    if (replay) {
      ui.show(
        '重复确认结果',
        `<div class="env-line"><b>${row.replayed ? '已返回原有工单' : '已登记'}</b></div>
       <dl><dt>原工单编号</dt><dd>${v.h(item.id)}</dd><dt>本次返回</dt><dd>${v.h(row.ticket_id)}</dd>
       <dt>请求编号</dt><dd class="mono">${v.h(requestId)}</dd><dt>工单状态</dt><dd>待人工审核</dd></dl>
       <p class="hint">${row.replayed && item.id === row.ticket_id ? '两次编号一致，未重复登记。' : '请核对登记记录。'}</p>`,
      );
    } else
      toast(
        path === 'cancel'
          ? '草稿已取消，未创建工单。'
          : `${row.replayed ? '已存在' : '已登记'} ${row.ticket_id} · 待人工审核`,
      );
  } catch (err) {
    await lists().catch(() => {});
    if (s.view === 'chat' && s.chat)
      setChat(await api('/conversations/' + s.chat.id).catch(() => s.chat));
    throw err;
  } finally {
    s.busy = false;
    // The composer takes its disabled attribute from busy during rendering.
    render();
  }
}
async function changeChat(data) {
  ui.dialog.close();
  const updated = await api('/conversations/' + s.chat.id, data, 'PATCH');
  await lists();
  if ('archived' in data) {
    s.archived = false;
    await openChat(updated.archived ? s.chats.find((c) => !c.archived)?.id : updated.id);
    toast(updated.archived ? '会话已归档，可在左侧归档中恢复。' : '已移回最近会话。');
  } else {
    Object.assign(s.chat, updated);
    render({ scroll: false });
  }
}
async function copy(text) {
  await navigator.clipboard.writeText(text);
  toast('已复制到剪贴板');
}
function exportChat() {
  const file = new Blob([JSON.stringify(s.chat, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(file);
  a.download = `KotoDesk-${s.owner}-${s.chat.id}.json`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  ui.dialog.close();
}
async function act(button) {
  const { act: name, key, doc } = button.dataset;
  notice.className = '';
  if (s.busy && !['close', 'close-drawer', 'mode'].includes(name)) {
    toast('正在处理，请稍候。');
    return;
  }
  switch (name) {
    case 'nav':
      if (key !== 'chat') await lists();
      Object.assign(s, { view: key, drawer: '', query: '', filter: 'all' });
      render();
      break;
    case 'filter':
      s.filter = key;
      render();
      break;
    case 'sidebar':
      drawer('sidebar');
      break;
    case 'close-drawer':
      drawer();
      break;
    case 'panel':
      if (window.innerWidth <= 1100) drawer('details');
      else {
        s.collapse = !s.collapse;
        el('.workspace').classList.toggle('collapsed', s.collapse);
      }
      break;
    case 'guide':
      ui.guide(s);
      break;
    case 'mode':
      ui.modeInfo(s);
      break;
    case 'accounts':
      ui.chooseAccount(s);
      break;
    case 'login':
      await login(key);
      break;
    case 'logout':
      await api('/logout', {});
      localStorage.setItem('koto-logout', '1');
      sessions?.postMessage('logout');
      activeOperation++;
      Object.assign(s, initial(), { health: s.health });
      root.innerHTML = v.signIn();
      ui.dialog.close();
      break;
    case 'chat':
      await openChat(key);
      break;
    case 'new':
      await openChat(null);
      break;
    case 'archived':
      s.archived = !s.archived;
      s.search = '';
      render({ scroll: false });
      break;
    case 'source':
      reveal(turnById(key), doc);
      break;
    case 'latest':
      reveal(s.chat.turns.at(-1));
      break;
    case 'copy-reply':
      await copy(turnById(key).reply);
      break;
    case 'copy-note':
      await copy(turnById(key).note);
      break;
    case 'copy-doc':
      await copy(s.currentDoc.text);
      break;
    case 'article':
      s.currentDoc =
        (s.view === 'chat' && turnById(s.selected)?.sources.find((d) => d.id === key)) ||
        s.articles.find((d) => d.id === key);
      ui.article(s.currentDoc);
      break;
    case 'trace': {
      const t = turnById(key);
      const { operations } = await api('/traces/' + t.trace_id);
      ui.traceView(t, operations);
      break;
    }
    case 'start':
    case 'try-exchange':
      ui.dialog.close();
      await openChat(null);
      await send(v.examples(s)[name === 'start' ? 0 : 3][1]);
      break;
    case 'examples':
      ui.exampleList(s);
      break;
    case 'fill':
      ui.dialog.close();
      s.input = key;
      el('#message').value = key;
      sizeComposer();
      el('#message').focus();
      break;
    case 'send':
      await send(key);
      break;
    case 'manage':
      ui.manage(s);
      break;
    case 'pin':
      await changeChat({ pinned: !s.chat.pinned });
      break;
    case 'archive':
      await changeChat({ archived: !s.chat.archived });
      break;
    case 'export':
      exportChat();
      break;
    case 'work-item': {
      const row = itemById(key);
      if (!row) {
        await lists();
        toast('申请已变化，请刷新后查看。');
        break;
      }
      ui.workItem(row, s.tickets);
      break;
    }
    case 'related':
      ui.dialog.close();
      await openChat(itemById(key).conversation_id);
      break;
    case 'confirm':
    case 'cancel':
    case 'verify-ticket':
      await processWork(itemById(key), name);
      break;
    case 'close':
      ui.dialog.close();
      break;
  }
}
document.addEventListener('click', (ev) => {
  const button = ev.target.closest('button[data-act]');
  if (button) act(button).catch(showError);
});
document.addEventListener('input', (ev) => {
  if (ev.target.id === 'chat-filter') {
    s.search = ev.target.value;
    el('.chat-list').innerHTML = v.listContent(s);
  }
  if (ev.target.id === 'message') {
    s.input = ev.target.value;
    sizeComposer();
  }
  if (ev.target.id === 'sub-search') {
    s.query = ev.target.value;
    el('#results').innerHTML = v.subResults(s);
  }
});
document.addEventListener('submit', (ev) => {
  ev.preventDefault();
  if (ev.target.id === 'rename-form')
    changeChat({ title: el('#new-title').value }).catch(showError);
  if (ev.target.id === 'ask-form') send(el('#message').value).catch(showError);
});
document.addEventListener('keydown', (ev) => {
  if (ev.isComposing || ev.keyCode === 229 || ui.dialog.open) return;
  if (ev.key === 'Escape') drawer();
  if (ev.target.id === 'message' && ev.key === 'Enter' && !ev.shiftKey) {
    ev.preventDefault();
    el('#ask-form').requestSubmit();
  }
  if (ev.key === '/' && !['INPUT', 'TEXTAREA'].includes(ev.target.tagName) && s.owner) {
    ev.preventDefault();
    if (s.view === 'chat' && window.innerWidth <= 820) drawer('sidebar');
    el(s.view === 'chat' ? '#chat-filter' : '#sub-search').focus();
  }
});
window.addEventListener('resize', () => {
  if (window.innerWidth > 1100 || (s.drawer === 'sidebar' && window.innerWidth > 820)) drawer();
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted) location.reload();
});
boot();
