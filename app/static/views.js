import { icon as i } from './icons.js';

export const h = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (x) =>
      ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
      })[x],
  );
const logo = '<img src="/static/assets/koto.svg" alt="" width="36" height="36">';
const brand = `<span class="brand">${logo}<b>KotoDesk</b></span>`;
const customer =
  '<img class="avatar" src="/static/assets/customer.svg" width="36" height="36" alt="">';
const label = (lang) => (lang === 'ja' ? '日语' : '中文');
const langTag = (lang) =>
  `<span class="lang-tag"><span class="flag ${lang}"></span>${label(lang)}</span>`;
const pageNames = {
  chat: ['chats', '客服工作台'],
  tickets: ['ticket', '售后工单'],
  knowledge: ['book', '知识库'],
};
const topicIcons = {
  error: ['print', 'indigo'],
  connection: ['wifi', 'sky'],
  width: ['layers', 'apricot'],
  order: ['package', 'teal'],
  exchange: ['swap', 'indigo'],
  exchange_review: ['ticket', 'teal'],
  unsupported: ['shield', 'lilac'],
  unknown: ['chat', 'sky'],
};
const tools = { get_order: '核验订单', create_ticket: '登记工单' };
const statuses = {
  ok: '已核验',
  unverified: '未能核对',
  timeout: '查单超时',
  unknown_status: '状态异常',
  in_transit: '运输中',
  delivered: '已送达',
  pending_review: '待人工审核',
  created: '已登记',
  replayed: '复用已有工单',
  rejected: '未通过',
};
export function when(ms, dateOnly = false) {
  const d = new Date(ms);
  const pad = (n) => String(n).padStart(2, '0');
  const date =
    d.toDateString() === new Date().toDateString()
      ? '今天'
      : `${d.getMonth() + 1} 月 ${d.getDate()} 日`;
  return dateOnly ? date : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
export const stamp = (ms) => `${when(ms, true)} ${when(ms)}`;
export const ib = (name, action, title, key = '', cls = '') =>
  `<button class="icon-btn ${cls}" data-act="${action}" data-key="${h(key)}" title="${h(title)}" aria-label="${h(title)}">${i(name)}</button>`;
const topicIcon = (topic) => {
  const [name, color] = topicIcons[topic] || topicIcons.unknown;
  return `<span class="topic ${color}">${i(name, 19)}</span>`;
};
export function signIn(error = '') {
  return `<main class="auth"><section>${brand}
    <h1>中日双语客服工作台</h1><p>选择模拟账号，继续上次的会话。</p>
    ${['u1', 'u2'].map((id) => `<button data-act="login" data-key="${id}"><span class="user-img ${id}">${id.toUpperCase()}</span><strong>演示账号 ${id}</strong>${i('arrow')}</button>`).join('')}
    <small>${error ? h(error) : '仅用于本机演示，所有订单均为模拟数据'}</small>
  </section></main>`;
}
export function header(s) {
  return `<header class="topbar">
    ${s.view === 'chat' ? ib('menu', 'sidebar', '打开会话列表', '', 'mobile-only') : ''}
    <button data-act="nav" data-key="chat" aria-label="KotoDesk 主页">${brand}</button>
    <nav>${Object.entries(pageNames)
      .map(
        ([view, [symbol, text]]) =>
          `<button data-act="nav" data-key="${view}" ${view === s.view ? 'aria-current="page"' : ''}>${i(symbol, 19)}${text}</button>`,
      )
      .join('')}</nav>
    <div class="top-tools">
      <button class="mode" data-act="mode"><em></em>${s.health.mode === 'offline' ? '离线运行' : '外部接口'}</button>
      <button class="guide" data-act="guide" aria-label="快速开始">${i('guide', 17)}<span>快速开始</span></button>
      <div class="vline"></div>
      <button class="account" data-act="accounts" aria-label="切换演示账号">
        <span class="user-img ${s.owner}">${s.owner.toUpperCase()}</span><span>演示账号 ${s.owner}</span>${i('down', 15)}
      </button>
    </div>
  </header>`;
}
export function listContent(s) {
  const term = s.search.trim().normalize('NFKC').toLowerCase();
  const rows = s.chats.filter(
    (c) =>
      c.archived === s.archived &&
      (c.title + ' ' + c.preview + ' ' + c.intent + ' ' + label(c.context.lang))
        .normalize('NFKC')
        .toLowerCase()
        .includes(term),
  );
  if (!rows.length)
    return `<p class="small-empty">${term ? '没有匹配的会话' : s.archived ? '暂无归档会话' : '点击「新建会话」开始咨询'}</p>`;
  return rows
    .map(
      (
        c,
      ) => `<button data-act="chat" class="chat-row ${c.id === s.chat?.id ? 'selected' : ''}" data-key="${c.id}">
      ${topicIcon(c.context.topic)}
      <span class="row-caption">
        <span><b>${h(c.title)}</b>${c.pinned ? i('pin', 13) : ''}</span>
        <small lang="${c.context.lang}">${h(c.preview)}</small>
      </span>
      <span class="lang-mini">${c.context.lang === 'ja' ? 'JA' : '中'}</span>
    </button>`,
    )
    .join('');
}
function sidebar(s) {
  const n = s.chats.filter((c) => !c.archived).length;
  const items = [...s.drafts, ...s.tickets];
  return `<aside class="sidebar" aria-label="会话与工单">
    <div class="sidebar-top">
      <div class="side-title"><h2>会话记录 <span class="count">${n}</span></h2>
      <button data-act="new" class="primary mini">${i('plus', 16)}新建会话</button></div>
      <label class="search-bar">${i('search', 17)}<input id="chat-filter" type="search" value="${h(s.search)}" placeholder="搜索会话" aria-label="搜索会话"><kbd>/</kbd></label>
      <div class="group-title"><span>${s.archived ? '已归档' : '最近会话'}</span>
        <button data-act="archived" title="${s.archived ? '返回最近会话' : '已归档会话'}">${i(s.archived ? 'left' : 'archive', 15)}${s.archived ? '返回' : '归档'}</button>
      </div>
    </div>
    <div class="chat-list">${listContent(s)}</div>
    <section class="ticket-dock">
      <button class="dock-title" data-act="nav" data-key="tickets">${i('ticket', 18)}售后工单 <span class="count">${s.tickets.length}</span>${i('right', 16)}</button>
      ${
        items.length
          ? items
              .slice(0, 3)
              .map(
                (t) => `<button class="tiny-ticket" data-act="work-item" data-key="${t.id}">
        <span>${h(t.order_id)} · ${h(t.model)} 换货</span>${badge(t)}
      </button>`,
              )
              .join('')
          : `<button class="dock-empty" data-act="nav" data-key="tickets">
        <img width="74" alt="" src="/static/assets/empty-ticket.svg"><span>暂无售后工单</span></button>`
      }
    </section>
  </aside>`;
}
const badge = (item) =>
  item.status
    ? '<span class="tag blue">待人工审核</span>'
    : '<span class="tag orange">待确认</span>';
function userLine(text, time, lang) {
  return `<div class="msg user">
    <div class="message-content"><div class="byline"><time>${time}</time><b>客户</b></div>
    <div class="bubble" lang="${lang}">${h(text)}</div></div>${customer}
  </div>`;
}
function answerLine(t, s) {
  const last = t.id === s.chat.turns.at(-1)?.id;
  const docButtons = t.sources
    .map(
      (d) =>
        `<button class="source-chip ${s.selected === t.id ? 'current' : ''}" data-act="source" data-key="${t.id}" data-doc="${h(d.id)}" title="查看引用原文">${i('file', 14)}${h(d.id)} · ${h(d.title)}${i('open', 13)}</button>`,
    )
    .join('');
  const actions =
    last && t.context.awaiting === 'model'
      ? ['K31', 'K46']
          .map(
            (model) =>
              `<button class="small-action" data-act="send" data-key="${model}">${i('print', 15)}${model}</button>`,
          )
          .join('')
      : '';
  const pending = t.draft?.state === 'pending';
  return `<div class="msg bot" id="turn-${t.id}">
    <div class="avatar">${logo}</div>
    <div class="message-content">
      <div class="byline"><b>Koto 助手</b><time>${when(t.created_at)}</time></div>
      <div class="bubble" lang="${t.context.lang}">${h(t.reply)}</div>
      ${pending ? `<button class="task-link" data-act="work-item" data-key="${t.draft.id}">${i('ticket', 17)}核对换货申请 · ${h(t.draft.order_id)} ${i('right', 16)}</button>` : ''}
      ${t.ticket ? `<button class="task-link" data-act="work-item" data-key="${t.ticket.id}">${i('ticket', 17)}查看工单 · ${t.ticket.id} ${i('right', 16)}</button>` : ''}
      <div class="answer-tools">
        ${docButtons || `<button class="source-chip" data-act="source" data-key="${t.id}">${i('terminal', 15)}订单查询结果${i('open', 13)}</button>`}
        ${ib('copy', 'copy-reply', '复制回复', t.id)}
        ${ib('terminal', 'trace', '查看运行记录', t.id)}
        ${t.retryable ? `<button class="retry small-action" data-act="send" data-key="${h(t.message)}">${i('rotate', 14)}重试</button>` : ''}
        ${actions}
      </div>
    </div>
  </div>`;
}
function welcome(s) {
  return `<div class="welcome"><div class="welcome-mark">${logo}${i('sparkle', 24)}</div>
     <h2>开始一次双语咨询</h2><p>输入中文或日语客户消息，或从下方挑选一个示例。</p>
     <div class="welcome-choices">
       ${examples(s)
         .slice(0, 4)
         .map(
           ([title, text, name], n) => `<button data-act="send" data-key="${h(text)}">
          ${topicIcon(name)}<b>${title}</b><small>${h(text)}</small></button>`,
         )
         .join('')}
     </div>
   </div>`;
}
export function examples(s) {
  const order = s.owner === 'u1' ? 'D731' : 'D953';
  return [
    ['追问打印机型号', '画面にＥ０４と出ます。', 'error'],
    ['蓝牙连接咨询', 'K46 を Bluetooth でつなげますか？', 'connection'],
    ['查询订单', `注文番号 ${order} の配送状況を教えてください。`, 'order'],
    ['申请换货', `${order} の交換をお願いします。`, 'exchange'],
    ['比较标签宽度', 'K31 和 K46 都能用 18 毫米标签卷吗？', 'width'],
    ['超出资料范围', 'K31 の保証期間は何年ですか？', 'unsupported'],
    ...(s.owner === 'u1' ? [['运输中申请换货', 'D842 还在运输中，我要申请换货。', 'exchange']] : []),
  ];
}
function quickActions(s) {
  const ctx = s.chat?.context;
  const jp = !ctx || ctx.lang === 'ja';
  const order = s.owner === 'u1' ? 'D731' : 'D953';
  const next = ctx?.models[0] === 'K31' ? 'K46' : 'K31';
  const items = [];
  if (ctx && ['error', 'connection', 'width'].includes(ctx.topic) && ctx.models.length === 1) {
    items.push(['swap', `切换到 ${next}`, jp ? `${next} の場合はどうですか？` : `那 ${next} 呢？`]);
  } else {
    items.push([
      'print',
      'E04 报错',
      jp ? '画面にＥ０４と出ます。' : '打印机显示 E04，怎么处理？',
    ]);
  }
  items.push([
    'package',
    '查询订单',
    jp
      ? `注文番号 ${order} の配送状況を確認したいです。`
      : `请帮我查一下订单 ${order} 的物流状态。`,
  ]);
  const requested = ctx?.order_id || order;
  items.push([
    'ticket',
    '申请换货',
    jp ? `${requested} の交換をお願いしたいです。` : `我想为订单 ${requested} 申请换货。`,
  ]);
  return items
    .map(
      ([icon, name, text]) =>
        `<button data-act="send" data-key="${h(text)}" title="${h(text)}">${i(icon, 15)}${name}</button>`,
    )
    .join('');
}
function composer(s) {
  return `<div class="compose">
    <div class="quick">${quickActions(s)}</div>
    <form class="input-box" id="ask-form">
      <textarea id="message" rows="2" maxlength="1000" placeholder="输入客户消息，支持中文或日语…" aria-label="客户消息">${h(s.input)}</textarea>
      <div class="input-tools">
        <button type="button" class="examples" data-act="examples">${i('bolt', 16)}示例问题${i('down', 13)}</button>
        <span class="spacer"></span><small id="count"></small><small class="key-hint">Enter 发送 · Shift + Enter 换行</small>
        <button type="submit" aria-label="发送消息" class="primary send" ${s.busy ? 'disabled' : ''}>${i('send', 17)}发送</button>
      </div>
    </form>
  </div>`;
}
export function messages(s) {
  let lastDate = '';
  const list = (s.chat?.turns || [])
    .map((t) => {
      const date = when(t.created_at, true);
      const divider = lastDate !== date ? `<div class="date"><span>${date}</span></div>` : '';
      lastDate = date;
      return (
        divider +
        (t.message != null ? userLine(t.message, when(t.created_at), t.context.lang) : '') +
        answerLine(t, s)
      );
    })
    .join('');
  const pending = s.pending
    ? userLine(s.pending, when(Date.now()), '') +
      `<div class="msg bot">${logo}<div class="loading"><span id="stage">正在处理</span><em></em><em></em><em></em></div></div>`
    : '';
  return list + pending || welcome(s);
}
function chat(s) {
  const c = s.chat;
  return `<main class="thread">
    <div class="thread-title">
      <h1>${c ? h(c.title) : '新会话'}</h1>
      ${c ? langTag(c.context.lang) : ''}
      ${c?.example ? '<span class="demo-tag">示例</span>' : ''}
      <span class="spacer"></span>
      ${c ? ib('more', 'manage', '会话操作') : ''}
      ${ib('panel', 'panel', '切换辅助面板', '', 'panel-toggle')}
    </div>
    <div id="messages" class="messages" role="log" aria-label="对话记录">${messages(s)}</div>
    ${composer(s)}
  </main>`;
}
function sourceCard(doc, selected = '') {
  return `<button class="source-card ${doc.id === selected ? 'highlight' : ''}" data-act="article" data-key="${h(doc.id)}">
      <span class="article-title"><span class="doc-id">${h(doc.id)}</span><b>${h(doc.title)}</b>${i('open', 15)}</span>
      <span class="source-text" lang="${doc.language}">${h(doc.text)}</span>
      <span class="meta">${label(doc.language)}原文<span class="dot"></span>${h(doc.version)}</span>
    </button>`;
}
export function workCard(row, tickets = []) {
  const related = tickets.filter((item) => item.order_id === row.order_id);
  const warning =
    !row.status && related.length
      ? `<p class="existing-ticket">此订单已有 ${related.length} 条待审核申请。确认后会另建工单。</p>`
      : '';
  return `<div class="work-card">
    <div class="card-title">${i('ticket', 18)}<b>换货申请</b>${badge(row)}</div>
    <dl>
      ${row.status ? `<dt>工单编号</dt><dd>${row.id}</dd>` : ''}
      <dt>订单号</dt><dd>${h(row.order_id)}</dd><dt>产品型号</dt><dd>${h(row.model)}</dd>
      <dt>核验状态</dt><dd class="success">${i('done', 14)}已送达</dd>
    </dl>
    ${warning}
    ${
      row.status
        ? `<p>申请已登记，最终结果待人工审核。</p>`
        : `<p>仅登记申请，换货结果需人工审核。</p><div class="work-actions"><button class="secondary" data-act="cancel" data-key="${row.id}">取消草稿</button>
       <button class="primary" data-act="confirm" data-key="${row.id}">确认登记</button></div>`
    }
  </div>`;
}
export function toolLine(e) {
  const data = e.data;
  const summary = [data.order_id, data.ticket_id, data.model, statuses[data.status]]
    .filter(Boolean)
    .join(' · ');
  return `<div class="tool-line">
     <div>${i(e.error ? 'info' : 'done', 16, e.error ? 'warn' : 'success')}<b>${tools[e.name] || h(e.name)}</b>
     <span>${h(statuses[e.outcome] || e.outcome)}</span></div>
     <small>${h(e.name)} · ${e.elapsed_ms} ms</small>
     ${summary ? `<p>${h(summary)}</p>` : ''}
   </div>`;
}
export function details(s) {
  const t = s.chat?.turns.find((t) => t.id === s.selected) || s.chat?.turns.at(-1);
  const head = `<div class="details-head">${i('sparkle', 20)}<h2>辅助面板</h2>
    <span class="spacer"></span>${t ? `<button data-act="trace" data-key="${t.id}">${i('activity', 15)}运行记录</button>` : ''}
    ${ib('x', 'close-drawer', '关闭辅助面板', '', 'close-drawer')}</div>`;
  if (!t)
    return (
      head +
      `<div class="await"><img width="150" src="/static/assets/printer.svg" alt=""><h3>等待客户消息</h3><p>这里会显示意图、资料原文、工具结果和待确认的申请。</p></div>`
    );
  const models = t.context.models;
  const inspected = s.chat.turns.at(-1).id !== t.id;
  const pending = t.draft?.state === 'pending' ? t.draft : null;
  const product = models.length > 0 && models.every((m) => ['K31', 'K46'].includes(m));
  return (
    head +
    `<div class="details-scroll">
    ${inspected ? `<button class="latest" data-act="latest">${i('history', 15)}正在查看历史回复 · 返回最新</button>` : ''}
    ${pending || t.ticket ? workCard(pending || t.ticket, s.tickets) : ''}
    ${
      !pending && !t.ticket
        ? `<div class="device">
      <div class="device-txt">
        <span>${product ? '产品型号' : '识别意图'}</span>
        <b class="${product ? '' : 'medium'}">${product ? h(models.join(' / ')) : h(t.intent)}</b>
        <small>${product ? h(t.intent) : t.context.awaiting === 'model' ? '等待补充型号' : label(t.context.lang) + '咨询'}</small>
      </div>
      <img src="/static/assets/printer.svg" alt="">
    </div>`
        : ''
    }
    <section class="evidence">
       <div class="section-title">${i('book', 17)}<h3>引用资料</h3><span class="count">${t.sources.length}</span>
         <button data-act="nav" data-key="knowledge">知识库 ${i('right', 14)}</button>
       </div>
       ${t.sources.map((d) => sourceCard(d, s.sourceId)).join('') || '<p class="muted">本次答复依据订单查询结果。</p>'}
    </section>
    <section class="tool-section">
      <div class="section-title">${i('terminal', 17)}<h3>工具调用</h3>${t.events.length ? `<span class="count">${t.events.length}</span>` : '<span class="unused">本轮未调用</span>'}</div>
      ${t.events.map(toolLine).join('')}
    </section>
    <section class="note">
      <div class="section-title">${i('note', 17)}<h3>内部备注</h3><span class="private">${i('lock', 12)}仅客服可见</span>
        ${ib('copy', 'copy-note', '复制内部备注', t.id)}</div>
      <p>${h(t.note)}</p>
    </section>
    ${t.error ? `<p class="error-inline">异常原因 · ${h(t.error)}</p>` : ''}
  </div>`
  );
}
export function workspace(s) {
  return `<div class="workspace ${s.collapse ? 'collapsed' : ''}" data-drawer="${s.drawer}">
    <button class="shade" data-act="close-drawer" aria-label="收起"></button>
    ${sidebar(s)}${chat(s)}
    <aside class="details" aria-label="辅助面板">${details(s)}</aside>
  </div>`;
}
export function subpage(s) {
  const knowledge = s.view === 'knowledge';
  const filters = knowledge
    ? [
        ['all', '全部资料'],
        ['K31', 'K31'],
        ['K46', 'K46'],
        ['policy', '业务规则'],
      ]
    : [
        ['all', '全部'],
        ['drafts', '待确认'],
        ['tickets', '待人工审核'],
      ];
  return `<main class="subpage"><div class="sub-inner">
    <div class="sub-head">
     <div><h1>${knowledge ? '知识库' : '售后工单'}</h1>
      <p>${knowledge ? '查看双语产品资料与售后处理规则。' : '核对换货申请，查看已登记的工单。'}</p></div>
      <button data-act="new" class="primary">${i('plus', 17)}新建会话</button>
    </div>
    <div class="sub-tools">
      <div class="filters">${filters.map(([key, name]) => `<button data-act="filter" data-key="${key}" class="${key === s.filter ? 'chosen' : ''}">${name}</button>`).join('')}</div>
      <label class="search-bar">${i('search', 17)}<input type="search" id="sub-search" placeholder="${knowledge ? '搜索资料、编号、型号' : '搜索订单号或工单编号'}" aria-label="搜索" value="${h(s.query)}"></label>
    </div>
    <div id="results">${subResults(s)}</div>
  </div></main>`;
}
export function subResults(s) {
  const term = s.query.trim().normalize('NFKC').toLowerCase();
  const matching = (str) => str.normalize('NFKC').toLowerCase().includes(term);
  if (s.view === 'knowledge') {
    const docs = s.articles.filter(
      (d) =>
        (s.filter === 'all' || (s.filter === 'policy' ? 'all' : s.filter) === d.model) &&
        matching([d.id, d.title, d.model, d.text, label(d.language)].join(' ')),
    );
    if (docs.length)
      return `<div class="library">${docs
        .map(
          (d) => `<button class="doc" data-act="article" data-key="${h(d.id)}">
      <span class="doc-head"><span class="doc-id">${h(d.id)}</span><span>${d.model === 'all' ? '业务规则' : h(d.model)}</span>${langTag(d.language)}</span>
      <strong>${h(d.title)}</strong>
      <span class="source-text" lang="${d.language}">${h(d.text)}</span>
      <span class="doc-foot">${h(d.version)}${i('open', 17)}</span></button>`,
        )
        .join('')}</div>`;
  } else {
    const rows = [
      ...(s.filter === 'tickets' ? [] : s.drafts),
      ...(s.filter === 'drafts' ? [] : s.tickets),
    ].filter((t) => matching([t.id, t.order_id, t.model].join(' ')));
    if (rows.length)
      return `<div class="ticket-table">
      <div class="table-head"><span>申请类型</span><span>订单号</span><span>工单编号</span><span>创建时间</span><span>当前状态</span><span></span></div>
      ${rows
        .map(
          (
            t,
          ) => `<button data-act="work-item" data-key="${t.id}"><b>${topicIcon('exchange')}${h(t.model)} 换货</b>
        <span>${h(t.order_id)}</span><span>${t.status ? t.id : '未登记'}</span><span>${stamp(t.created_at)}</span>
        <span>${badge(t)}</span>${i('right', 17)}</button>`,
        )
        .join('')}</div>`;
    if (!term && s.filter === 'all')
      return `<div class="sub-empty"><img width="108" alt="" src="/static/assets/empty-ticket.svg"><h2>还没有售后申请</h2>
      <p>在会话中输入换货需求，核验订单后可生成草稿。</p><button class="primary" data-act="try-exchange">试用换货示例 ${i('arrow', 16)}</button></div>`;
  }
  return '<p class="sub-empty">没有匹配的结果，请尝试其他关键词或筛选条件。</p>';
}
