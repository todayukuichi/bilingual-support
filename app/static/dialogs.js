import { icon as i } from './icons.js';
import { h, ib, examples, stamp, workCard, toolLine } from './views.js';

export const dialog = document.querySelector('#dialog');
export function show(title, body, variant = '') {
  dialog.className = variant;
  dialog.innerHTML = `<div class="dialog-top"><h2 id="dialog-title">${h(title)}</h2>${ib('x', 'close', '关闭')}</div>
    <div class="dialog-body">${body}</div>`;
  if (!dialog.open) dialog.showModal();
}
export function chooseAccount(s) {
  show(
    '切换演示账号',
    `<p class="intro">切换后只展示选中账号的会话与售后申请。</p>
    ${['u1', 'u2']
      .map(
        (id) => `<button class="option" data-act="login" data-key="${id}">
      <span class="user-img ${id}">${id.toUpperCase()}</span><b>演示账号 ${id}</b>
      ${s.owner === id ? `<span class="active-check">当前账号 ${i('check', 17)}</span>` : i('right', 17)}
    </button>`,
      )
      .join('')}
    <button class="logout" data-act="logout">${i('exit', 17)}退出登录</button>`,
    'small',
  );
}
export function modeInfo(s) {
  show(
    '运行环境',
    `<div class="env-line">${i('done', 20, 'success')}<b>服务已连接</b></div>
    <dl><dt>对话处理</dt><dd>${s.health.planner === 'live' ? '外部结构化模型' : '本地双语规则'}</dd>
    <dt>知识检索</dt><dd>${s.health.retriever === 'remote' ? '远程检索 · 本地核验' : '本地词表 · ' + s.articles.length + ' 篇资料'}</dd>
    <dt>业务数据</dt><dd>SQLite · 模拟订单</dd>
    <dt>向客户发信</dt><dd>不发送</dd></dl>
    <p class="hint">${s.health.mode === 'offline' ? '本次运行无需模型密钥，消息与记录仅在本机处理。' : '当前配置会将消息发送给已配置的外部接口，请只使用模拟数据。'}</p>`,
    'small',
  );
}
export function exampleList(s) {
  show(
    '示例问题',
    `<p class="intro">选择后填入输入框，可修改后再发送。</p>
    ${examples(s)
      .map(
        ([name, text]) => `<button class="example-row" data-act="fill" data-key="${h(text)}">
       <span><b>${name}</b><small>${h(text)}</small></span>${i('arrow', 16)}</button>`,
      )
      .join('')}`,
  );
}
export function guide(s) {
  const id = s.owner === 'u1' ? 'D731' : 'D953';
  show(
    '快速开始',
    `<p class="intro">从日语报错开始，查看资料并处理换货请求。</p>
    <ol class="steps">
      <li><b>让助手先追问型号</b><p>新建会话并发送「画面にＥ０４と出ます。」。先选择 K31，在辅助面板查看中文资料 A2 与日语回复。</p></li>
      <li><b>切换为 K46</b><p>点击输入框上方的「切换到 K46」。回答应改用日文资料 B2，提示核对标签宽度。</p></li>
      <li><b>查看订单和草稿</b><p>点「查询订单」核对 ${id}，再点「申请换货」。只有人工确认后才会创建待审核工单。</p></li>
      <li><b>撤回或继续</b><p>发送「やっぱりやめます。」撤回当前草稿。若要继续，请重新申请，核对新草稿后点「确认登记」。</p></li>
    </ol>
    <div class="hint">所有数据均为虚构样例。${s.health.mode === 'offline' ? '消息与操作仅在本机处理。' : '问题将交由配置的外部接口处理，请勿输入真实个人资料。'}不会向客户发信或提交真实申请。</div>
    <button class="primary wide" data-act="start">${i('guide', 17)}新建会话并发送第一问</button>`,
  );
}
export function manage(s) {
  const c = s.chat;
  show(
    '会话操作',
    `<form id="rename-form">
    <label for="new-title">会话名称</label><div class="rename"><input id="new-title" maxlength="48" value="${h(c.title)}" required><button class="primary">保存</button></div>
  </form>
  <button class="option" data-act="pin">${i('pin')}${c.pinned ? '取消置顶' : '置顶会话'}</button>
  <button class="option" data-act="archive">${i('archive')}${c.archived ? '移回最近会话' : '归档会话'}</button>
  <button class="option" data-act="export">${i('save')}导出完整记录（JSON）</button>`,
    'small',
  );
}
export function article(doc) {
  show(
    doc.title,
    `<div class="article-meta"><span class="doc-id">${h(doc.id)}</span>
      <span>${doc.model === 'all' ? '通用规则' : h(doc.model)}</span><span>${doc.language === 'ja' ? '日语' : '中文'}原文</span><span>${h(doc.version)}</span></div>
    <p class="article-body" lang="${doc.language}">${h(doc.text)}</p>
    <div class="dialog-actions"><button data-act="copy-doc" data-key="${h(doc.id)}" class="secondary">${i('copy', 16)}复制原文</button><button class="primary" data-act="close">完成</button></div>`,
  );
}
export function workItem(item, tickets) {
  show(
    item.status ? '工单详情' : '申请摘要',
    workCard(item, tickets) +
      `
    <p class="foot-detail">创建于 ${stamp(item.created_at)}</p>
    <button class="option" data-act="related" data-key="${item.id}">${i('chat', 17)}查看关联会话 ${i('right', 16)}</button>
    ${item.status ? `<button class="option" data-act="verify-ticket" data-key="${item.id}">${i('rotate', 17)}重放同一确认请求，验证防重</button>` : ''}`,
  );
}
export function traceView(t, operations) {
  const docIds = (ids) => ids.map(h).join('、') || '无';
  show(
    '运行记录',
    `<dl class="trace-data">
    <dt>请求编号</dt><dd class="mono">${h(t.trace_id)}</dd>
    <dt>处理模式</dt><dd>${t.mode === 'offline' ? '本地离线' : '外部接口'}</dd>
    <dt>识别意图</dt><dd>${h(t.intent)}</dd><dt>动作</dt><dd class="mono">${h(t.action)}</dd>
    <dt>候选资料</dt><dd>${docIds(t.retrieved_ids)}</dd><dt>回答依据</dt><dd>${docIds(t.source_ids)}</dd>
    <dt>服务处理</dt><dd>${t.elapsed_ms} ms</dd>
    ${t.error ? `<dt>异常原因</dt><dd class="warn">${h(t.error)}</dd>` : ''}
  </dl><h3>操作日志</h3>${operations
    .map(
      (op) => `<div class="op"><b>${h(op.operation)}</b><span>${h(op.outcome)}</span>
      <span>${op.elapsed_ms} ms</span></div>`,
    )
    .join('')}
  ${t.events.map(toolLine).join('')}
  <p class="hint">业务规则可直接引用。服务处理耗时不含网络往返，各步骤可能嵌套。</p>`,
  );
}
