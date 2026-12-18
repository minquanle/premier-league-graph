// Premier League Graph: chat-first interface. Plain DOM, no build step.

// ------------------------------------------------------------------ helpers
const $ = (sel, root = document) => root.querySelector(sel);
const vi = new Intl.NumberFormat('vi-VN');
const int = n => (n == null ? '—' : vi.format(n));
const dec = (n, d = 3) => (n == null ? '—' : new Intl.NumberFormat('vi-VN', { minimumFractionDigits: d, maximumFractionDigits: d }).format(n));
const fold = s => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'd').toLowerCase();
const KIND_VI = { Club: 'CLB', Player: 'Cầu thủ', Coach: 'HLV', Agent: 'Người đại diện', Person: 'Nhân vật' };
const KIND_PLURAL = { Club: 'CLB', Player: 'cầu thủ', Coach: 'HLV', Agent: 'người đại diện', Person: 'nhân vật' };

function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k === 'html') el.innerHTML = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat(Infinity)) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
}
const years = (a, b) => { const x = (a || '').slice(0, 4), y = (b || '').slice(0, 4); return x && y && x !== y ? `${x}–${y}` : x || y || '—'; };
const glyph = kind =>h('i', { class: `glyph ${kind || 'Person'}`, 'aria-hidden': 'true' });
const entButton = (name, kind) => h('button', { type: 'button', class: 'ent', onclick: () => openEntity(name) }, name);
const chip = (name, kind) => h('button', { type: 'button', class: 'chip', onclick: () => openEntity(name), title: KIND_VI[kind] }, glyph(kind), name);

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
// Minimal Markdown for answer text built by the pipeline: bold, italics, links, lists, paragraphs.
function md(text) {
  const inline = s => escapeHtml(s)
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|\s)_([^_]+)_(?=$|[\s.,;])/g, '$1<em>$2</em>');
  return (text || '').split(/\n{2,}/).map(block => {
    const lines = block.split('\n');
    if (lines.every(l => /^- /.test(l))) return '<ul>' + lines.map(l => `<li>${inline(l.slice(2))}</li>`).join('') + '</ul>';
    if (lines.length > 1 && lines.slice(1).every(l => /^\d+\. /.test(l)))
      return `<p>${inline(lines[0])}</p><ol>` + lines.slice(1).map(l => `<li>${inline(l.replace(/^\d+\. /, ''))}</li>`).join('') + '</ol>';
    return `<p>${lines.map(inline).join('<br>')}</p>`;
  }).join('');
}

async function api(path, body, method) {
  try {
    const res = await fetch(path, { method: method || (body ? 'POST' : 'GET'),
      ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}) });
    const data = await res.json();
    return res.ok ? data : { ok: false, ...data, message: data.message || (typeof data.detail === 'string' ? data.detail : 'Yêu cầu chưa hợp lệ, bạn thử lại nhé.') };
  } catch (error) {
    return { ok: false, message: 'Không kết nối được máy chủ ứng dụng.' };
  }
}

const tip = $('#tip');
function showTip(html, x, y) {
  tip.innerHTML = html; tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = Math.min(x + 14, innerWidth - r.width - 8) + 'px';
  tip.style.top = Math.max(8, y - r.height - 10) + 'px';
}
const hideTip = () => { tip.hidden = true; };

// ------------------------------------------------------------------ state and status
const S = { status: null, names: null, busy: false, constellation: null, nets: [], canvasEntity: null,
  conversation: null, turns: [], conversations: [] };

function rememberConversation(id) {
  try { localStorage.setItem('plg.conversation', id); } catch (_) { /* history still lives on the server */ }
}
function memoryHint(memory = {}) {
  const focus = (memory.focus || []).map(x => x.name).join(' và ');
  $('#memoryHint').textContent = focus ? `Đang nói về ${focus}` : '';
}
async function listConversations() {
  const data = await api('/api/conversations');
  S.conversations = data.conversations || [];
  renderHistory();
}

// ------------------------------------------------------------------ conversation sidebar
const DAY = 86400000;
function historyGroup(updated) {
  const d = new Date(updated), today = new Date(); today.setHours(0, 0, 0, 0);
  if (d >= today) return 'Hôm nay';
  if (d >= today - DAY) return 'Hôm qua';
  if (d >= today - 7 * DAY) return '7 ngày qua';
  return 'Cũ hơn';
}
function historyWhen(updated) {
  const d = new Date(updated);
  return historyGroup(updated) === 'Hôm nay' ? d.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' });
}
function renderHistory() {
  const q = fold($('#historySearch').value.trim());
  // Conversations that were opened but never asked anything stay out of the list.
  const items = S.conversations.filter(c => c.turn_count > 0 && (!q || fold(c.title).includes(q)));
  const list = $('#historyList');
  if (!items.length) {
    list.replaceChildren(h('p', { class: 'side-empty' }, q ? 'Không có cuộc trò chuyện nào khớp.' : 'Các cuộc trò chuyện của bạn sẽ hiện ở đây.'));
    return;
  }
  const groups = new Map();
  for (const c of items) {
    const g = historyGroup(c.updated);
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(c);
  }
  list.replaceChildren(...[...groups].map(([title, convs]) => h('section', { class: 'side-group' }, h('h5', {}, title),
    convs.map(c => {
      const current = c.id === S.conversation;
      const del = h('button', { type: 'button', class: 'side-del', title: 'Xóa cuộc trò chuyện', 'aria-label': `Xóa “${c.title}”`,
        html: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 6.5h9M8.5 6.5V5h3v1.5M7 6.5l.6 8.5h4.8l.6-8.5"/></svg>' });
      del.addEventListener('click', e => { e.stopPropagation(); deleteConversation(c); });
      const row = h('div', { class: 'side-item' + (current ? ' current' : ''), role: 'button', tabindex: '0',
          'aria-current': current ? 'true' : null, title: `${c.title}
${c.turn_count} câu hỏi · ${historyWhen(c.updated)}` },
        h('span', { class: 'side-item-title' }, c.title), del);
      const open = async () => {
        if (!wide.matches) setSidebar(false);
        if (!current) await loadConversation(c.id);
        input.focus();
      };
      row.addEventListener('click', open);
      row.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
      return row;
    }))));
}
async function deleteConversation(c) {
  if (S.busy || !confirm(`Xóa cuộc trò chuyện “${c.title}” và những điều đã ghi nhớ trong đó?`)) return;
  const data = await api('/api/conversations/' + encodeURIComponent(c.id), null, 'DELETE');
  if (!data.ok) return;
  if (c.id === S.conversation) await newConversation(); else await listConversations();
}
// Hidden by default; on wide screens the choice to open it is remembered. On narrow screens it is a drawer.
function setSidebar(open, remember = false) {
  $('#view-ask').dataset.sidebar = open ? 'open' : 'closed';
  $('#sideOpen').setAttribute('aria-expanded', String(open));
  if (remember) try { localStorage.setItem('plg.sidebar', open ? 'open' : 'closed'); } catch (_) {}
}
$('#sideClose').addEventListener('click', () => setSidebar(false, wide.matches));
$('#sideOpen').addEventListener('click', () => setSidebar(true, wide.matches));
$('#sideScrim').addEventListener('click', () => setSidebar(false));
$('#historySearch').addEventListener('input', renderHistory);
$('#newConversationMini').addEventListener('click', () => $('#newConversation').click());

function displayTurn(question, result) {
  const answer = renderAnswer(result);
  const ai = h('div', { class: 'msg-ai' }, explained(result) ? reasoning(result, reasonSummary(result)) : null, answer, actions({ question, ...result }, answer));
  const el = h('article', { class: 'turn' }, h('div', { class: 'msg-user' }, h('div', { class: 'bubble' }, question)), ai);
  $('#turns').append(el);
  return el;
}
async function loadConversation(id) {
  if (S.busy) return;
  const data = await api('/api/conversations/' + encodeURIComponent(id));
  if (!data.id) return newConversation();
  S.conversation = data.id; rememberConversation(data.id);
  S.turns = (data.turns || []).map(t => t.result);
  $('#turns').replaceChildren();
  for (const t of data.turns || []) displayTurn(t.question, t.result);
  setEmpty(!S.turns.length);
  memoryHint(data.memory); await listConversations();
  const scroll = $('.thread-inner'); scroll.scrollTop = scroll.scrollHeight;
  if (wide.matches && S.turns.at(-1)?.path_diagram) showAnswerGraph(S.turns.at(-1));
}
async function newConversation() {
  if (S.busy) return;
  // Already on an empty conversation: reuse it instead of piling up empty ones.
  if (S.conversation && !S.turns.length) { $('#turns').replaceChildren(); setEmpty(true); memoryHint(); return; }
  const data = await api('/api/conversations', {});
  if (!data.id) { $('#memoryHint').textContent = data.message || 'Chưa mở được cuộc trò chuyện. Bạn thử tải lại trang nhé.'; return; }
  S.conversation = data.id; S.turns = []; rememberConversation(data.id);
  $('#turns').replaceChildren(); setEmpty(true); memoryHint();
  await listConversations();
}
async function initConversations() {
  let id; try { id = localStorage.getItem('plg.conversation'); } catch (_) {}
  if (id) await loadConversation(id); else await newConversation();
}
$('#newConversation').addEventListener('click', async () => {
  await S.ready; await newConversation(); showConstellation();
  if (!wide.matches) setSidebar(false);
  input.focus();
});

async function refreshStatus() {
  const data = await api('/api/status');
  S.status = data;
  const graphOk = data.graph && data.graph.ok;
  const model = (data.model && data.model.state) || 'offline';
  const g = $('#statusGraph'), m = $('#statusModel');
  g.dataset.state = graphOk ? 'ready' : 'offline';
  g.title = graphOk ? `Neo4j: ${int(data.graph.nodes)} nút · graph ${data.graph.run}` : (data.graph && data.graph.message) || 'Neo4j chưa chạy';
  m.dataset.state = model;
  m.title = { ready: 'Qwen3-4B đã kết nối', connecting: 'Đang tìm phiên Kaggle', offline: 'Chưa có phiên Qwen3-4B trên Kaggle' }[model];
  $('#modelNotice').hidden = model === 'ready';
  $('#retryModel').textContent = model === 'connecting' ? 'Đang tìm…' : 'Thử kết nối lại';
  if (graphOk) {
    const s = data.graph;
    $('#introEyebrow').textContent = `Mạng quan hệ bóng đá Anh · ${s.years[0]}–${s.years[1]}`;
    $('#introLede').textContent = `Bạn muốn tìm hiểu về ai? Mình dựa vào kho dữ liệu ${int(s.nodes)} nhân vật và CLB để giải thích các mối liên hệ, dẫn nguồn và nối tiếp câu chuyện cùng bạn.`;
  }
  if (!$('#suggestions').children.length && data.examples) {
    $('#suggestions').append(...data.examples.map(q => h('li', {}, h('button', { type: 'button', onclick: () => submit(q) }, h('span', {}, q)))));
  }
  clearTimeout(S.statusTimer);
  S.statusTimer = setTimeout(refreshStatus, model === 'ready' ? 60000 : model === 'connecting' ? 4000 : 15000);
  return data;
}
$('#retryModel').addEventListener('click', async () => { await api('/api/model/connect', {}); refreshStatus(); });

// ------------------------------------------------------------------ views
function route() {
  const view = location.hash === '#toan-canh' ? 'overview' : location.hash === '#tim-duong' ? 'paths' : 'ask';
  $('#view-ask').hidden = view !== 'ask';
  $('#view-overview').hidden = view !== 'overview';
  $('#view-paths').hidden = view !== 'paths';
  document.querySelectorAll('.tabs a').forEach(a => (a.dataset.view === view ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  if (view === 'overview' && !S.overviewDone) renderOverview();
  if (view === 'paths') {
    loadPathPlayers();
    requestAnimationFrame(() => pathSearch.net?.fit({ maxZoomLevel: 1 }));
  }
}
addEventListener('hashchange', route);

// ------------------------------------------------------------------ graph drawing (vis-network)
function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
const SHAPE = { Club: 'square', Player: 'dot', Coach: 'diamond', Agent: 'triangle', Person: 'dot' };

function drawGraph(container, payload, { labels = 'all', onNode = openEntity, answers = [], pathMode = false, track = true } = {}) {
  if (!window.vis || !payload.nodes.length) {
    container.append(h('div', { class: 'empty-graph' }, 'Không có cạnh nào để vẽ.'));
    return null;
  }
  const surface = css('--bg'), ink = css('--ink'), ink2 = css('--ink-2'), ink3 = css('--ink-3'), faint = css('--line-2');
  const kindColor = k => css(`--k-${(k || 'person').toLowerCase()}`) || ink3;
  const total = payload.nodes.length;
  // Big answer graphs (e.g. 74 nodes through teammates) name only the question's and the answer's nodes;
  // every other node still shows its name on hover.
  const dense = labels !== 'ranked' && total > 32;
  const answerSet = new Set(answers);
  const nodes = payload.nodes.map(n => {
    const ranked = n.rank != null;
    const isAnswer = answerSet.has(n.id);
    const size = n.focus ? 13 : isAnswer ? 8 : ranked ? 5 + 8 * (1 - (n.rank - 1) / total) : dense ? 4.5 : 7;
    const showLabel = n.focus || isAnswer || (labels === 'all' && !dense) || (ranked && n.rank <= 16);
    const c = kindColor(n.kind);
    return {
      id: n.id, level: n.level, label: showLabel ? (pathMode ? n.id.replace(/ (?!.* )/, '\n') : n.id) : undefined, title: `${n.id} · ${KIND_VI[n.kind] || ''}`,
      shape: SHAPE[n.kind] || 'dot', size: n.kind === 'Club' ? size * 0.85 : size,
      color: { background: c, border: surface, highlight: { background: c, border: ink }, hover: { background: c, border: ink } },
      borderWidth: 2, borderWidthSelected: 2,
      font: { face: 'Be Vietnam Pro', size: n.focus ? 15 : pathMode ? 14 : 12, color: n.focus ? ink : ink2, strokeWidth: 4, strokeColor: surface,
              bold: { face: 'Be Vietnam Pro', mod: '600' } },
      labelHighlightBold: false,
    };
  });
  const edges = payload.edges.map((e, i) => ({
    id: i, from: e.from, to: e.to, title: `${e.from} — ${e.label} — ${e.to}`,
    arrows: { to: { enabled: e.rel !== 'TEAMMATE_OF', scaleFactor: 0.42 } },
    color: { color: pathMode ? ink3 : e.derived ? faint : ink3, highlight: ink, hover: ink, inherit: false },
    label: pathMode && payload.edges.length <= 8 ? e.label : undefined,
    font: { face: 'Be Vietnam Pro', size: 10, color: ink2, strokeWidth: 4, strokeColor: surface, align: 'top' },
    width: pathMode ? 1.6 : e.derived ? 1 : 1.3, smooth: false,
  }));
  const data = { nodes: new vis.DataSet(nodes), edges: new vis.DataSet(edges) };
  const net = new vis.Network(container, data, {
    autoResize: true,
    layout: pathMode ? { hierarchical: { enabled: true, direction: 'LR', sortMethod: 'directed',
      levelSeparation: 190, nodeSpacing: 44, treeSpacing: 100, blockShifting: false, parentCentralization: true } } : { randomSeed: 11 },
    physics: pathMode ? false : {
      solver: 'forceAtlas2Based', minVelocity: 0.75,
      // Ranked overviews stay compact; answer and ego graphs (often star-shaped) get room for their labels.
      forceAtlas2Based: labels === 'ranked' || dense
        ? { gravitationalConstant: -55, centralGravity: 0.015, springLength: dense ? 70 : 85, springConstant: 0.06, avoidOverlap: 0.5 }
        : { gravitationalConstant: -140, centralGravity: 0.01, springLength: total > 24 ? 150 : 120, springConstant: 0.05, avoidOverlap: 0.9 },
      stabilization: { iterations: 300, fit: true },
    },
    interaction: { hover: true, tooltipDelay: 120, keyboard: false, zoomSpeed: 0.6, hideEdgesOnDrag: total > 60 },
  });
  if (pathMode) requestAnimationFrame(() => { net.fit({ maxZoomLevel: 1 }); net.moveTo({ scale: net.getScale() * 0.88 }); });
  // maxZoomLevel keeps a three-node answer from being blown up to fill the panel. fit() frames node centres only,
  // so step back 12% to keep the labels of the outermost nodes inside the panel.
  net.once('stabilizationIterationsDone', () => {
    net.setOptions({ physics: false });
    net.fit({ maxZoomLevel: 1.15 });
    net.moveTo({ scale: net.getScale() * 0.88, animation: { duration: 400, easingFunction: 'easeOutCubic' } });
  });
  net.on('click', p => { if (p.nodes.length && onNode) onNode(p.nodes[0]); });
  // Hovering a node keeps it and its neighbours, and fades the rest.
  net.on('hoverNode', ({ node }) => {
    container.style.cursor = 'pointer';
    const keep = new Set([node, ...net.getConnectedNodes(node)]);
    data.nodes.update(nodes.map(n => ({ id: n.id, opacity: keep.has(n.id) ? 1 : 0.16 })));
    data.edges.update(edges.map(e => ({ id: e.id, color: { ...e.color, opacity: e.from === node || e.to === node ? 1 : 0.12 } })));
  });
  net.on('blurNode', () => {
    container.style.cursor = '';
    data.nodes.update(nodes.map(n => ({ id: n.id, opacity: 1 })));
    data.edges.update(edges.map(e => ({ id: e.id, color: { ...e.color, opacity: 1 } })));
  });
  if (track) S.nets.push(net);
  return net;
}

function legend(payload) {
  const kinds = [...new Set(payload.nodes.map(n => n.kind))].sort((a, b) => Object.keys(KIND_VI).indexOf(a) - Object.keys(KIND_VI).indexOf(b));
  const hasNews = payload.edges.some(e => !e.derived), hasDerived = payload.edges.some(e => e.derived);
  return h('div', { class: 'legend' },
    kinds.map(k => h('span', {}, glyph(k), KIND_VI[k])),
    hasNews ? h('span', {}, h('i', { class: 'edge-key' }), 'trích từ báo') : null,
    hasDerived ? h('span', {}, h('i', { class: 'edge-key derived' }), 'suy diễn (Wikidata)') : null);
}

// ------------------------------------------------------------------ canvas (right panel)
function setCanvas(title, content, { back = false } = {}) {
  S.nets.forEach(n => n.destroy());
  S.nets = [];
  $('#canvasTitle').textContent = title;
  $('#canvasBack').hidden = !back;
  const body = $('#canvasBody');
  body.replaceChildren(content);
  body.scrollTop = 0;
}
function openCanvas() { $('#view-ask').dataset.canvas = 'open'; }
const wide = matchMedia('(min-width: 1081px)');
$('#canvasClose').addEventListener('click', () => { $('#view-ask').dataset.canvas = 'closed'; });
$('#canvasOpen').addEventListener('click', openCanvas);
$('#canvasBack').addEventListener('click', () => showConstellation());

async function showConstellation() {
  S.canvasEntity = null;
  const stage = h('div', { class: 'stage fade' });
  setCanvas('Mạng đồng đội', stage);
  stage.append(h('div', { class: 'loading' }, 'Đang dựng mạng đồng đội…'));
  S.constellation = S.constellation || await api('/api/constellation');
  const c = S.constellation;
  if (!c.nodes) { stage.replaceChildren(h('div', { class: 'empty-graph' }, c.message || 'Chưa tải được mạng.')); return; }
  const graph = h('div', { class: 'stage-graph' });
  stage.replaceChildren(
    h('div', { class: 'stage-head' },
      h('h3', {}, 'Những người trung tâm nhất'),
      h('p', {}, `${c.size} người có PageRank cao nhất trong mạng đồng đội ${int(c.people)} người, mỗi người nối với 3 đồng đội trung tâm nhất của họ. Bấm vào một người để xem chân dung.`)),
    graph, legend(c));
  await document.fonts.ready;
  drawGraph(graph, c, { labels: 'ranked' });
}

function showAnswerGraph(turn) {
  if (turn.path_diagram?.paths?.length) return showPathDiagram(turn);
  const g = turn.graph;
  S.canvasEntity = null;
  const graph = h('div', { class: 'stage-graph' });
  const news = g.edges.filter(e => !e.derived).length;
  setCanvas('Đồ thị con của câu trả lời', h('div', { class: 'stage fade' },
    h('div', { class: 'stage-head' }, h('h3', {}, turn.question),
      h('p', {}, `${int(g.nodes.length)} nút · ${int(g.edges.length)} cạnh` + (news && news < g.edges.length ? ` (${int(news)} trích từ báo)` : '') + '. Di chuột lên một nút để làm nổi bật các mối nối của nó.')),
    graph, legend(g)), { back: true });
  const answers = (turn.packets || turn.rows || []).map(p => (p.data || p).name).filter(Boolean);
  drawGraph(graph, g, { answers });
  openCanvas();
}

function showPathDiagram(turn) {
  const d = turn.path_diagram, levels = new Map();
  d.paths.forEach(p => p.nodes.forEach((name, i) => levels.set(name, Math.min(levels.get(name) ?? i, i))));
  const edgeKey = e => e.rel === 'TEAMMATE_OF' ? [e.from, e.to].sort().join('\0') + '\0' + e.rel : [e.from,e.to,e.rel].join('\0');
  const keys = new Set(d.paths.flatMap(p => p.steps.map(edgeKey)));
  const g = { nodes: turn.graph.nodes.filter(n => levels.has(n.id)).map(n => ({ ...n,
      level: levels.get(n.id), focus: d.endpoints.includes(n.id) })),
    edges: turn.graph.edges.filter(e => keys.has(edgeKey(e))) };
  S.canvasEntity = null;
  const graph = h('div', { class: 'stage-graph', role: 'img', 'aria-label': 'Sơ đồ đường đi từ ' + d.endpoints.join(' đến ') });
  const list = h('ol', { class: 'path-list' });
  const constraints = d.constraints || {};
  const conditions = [];
  if (constraints.exact_edges != null) conditions.push(`Đúng ${constraints.exact_edges - 1} người trung gian`);
  if (constraints.required?.length) conditions.push('Bắt buộc qua: ' + constraints.required.join(', '));
  if (constraints.avoided?.length) conditions.push('Tránh: ' + constraints.avoided.join(', '));
  let net;
  const fit = () => { if (net) { net.fit({ maxZoomLevel: 1 }); net.moveTo({ scale: net.getScale() * 0.88 }); } };
  const controls = h('div', { class: 'path-controls', 'aria-label': 'Điều khiển sơ đồ' },
    h('button', { type: 'button', 'aria-label': 'Thu nhỏ sơ đồ', onclick: () => net && net.moveTo({ scale: net.getScale() / 1.25 }) }, '−'),
    h('button', { type: 'button', 'aria-label': 'Phóng to sơ đồ', onclick: () => net && net.moveTo({ scale: net.getScale() * 1.25 }) }, '+'),
    h('button', { type: 'button', onclick: fit }, 'Vừa khung'));
  const caveat = d.kind === 'shared_teammates'
    ? 'Mỗi nhánh đi qua một đồng đội chung; không khẳng định hai điểm đầu–cuối từng cùng đội.'
    : 'Các cạnh đồng đội được suy ra từ giai đoạn cùng CLB trong Wikidata.';
  setCanvas('Sơ đồ đường đi', h('div', { class: 'stage path-stage fade' },
    h('div', { class: 'stage-head' }, h('p', { class: 'eyebrow' }, 'KẾT NỐI TRONG ĐỒ THỊ'),
      h('h3', {}, d.endpoints.join(' → ')),
      h('p', {}, `${int(g.nodes.length)} nút · ${int(g.edges.length)} cạnh · ${int(d.paths.length)} chuỗi hiển thị`),
      conditions.length ? h('p', { class: 'path-conditions' }, conditions.join(' · ')) : null),
    h('div', { class: 'path-chart' }, graph, controls), legend(g),
    h('section', { class: 'path-chains', 'aria-label': 'Chuỗi kết nối' },
      h('h4', {}, 'Chuỗi kết nối'), h('p', {}, 'Chọn một chuỗi để làm nổi bật trên sơ đồ. Bấm vào nút để xem chân dung.'), list,
      d.available > d.paths.length ? h('p', {}, `Hiển thị ${d.paths.length} trong ${d.available} chuỗi có trong kết quả.`) : null,
      h('p', { class: 'path-note' }, caveat))), { back: true });
  openCanvas();
  net = drawGraph(graph, g, { pathMode: true });
  d.paths.forEach((p, i) => {
    const button = h('button', { type: 'button', class: 'path-choice', 'aria-pressed': 'false',
      onclick: () => {
        list.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
        if (net) {
          net.setSelection({ nodes: p.nodes, edges: g.edges.map((e, index) => ({ e, index }))
            .filter(({e}) => p.steps.some(s => edgeKey(s) === edgeKey(e))).map(({index}) => index) }, { highlightEdges: false });
        }
      } }, h('span', { class: 'path-index' }, String(i + 1).padStart(2, '0')),
      h('span', { class: 'path-sequence' }, p.nodes.flatMap((name, j) => [j ? h('span', { class: 'path-link' },
        ' → ', h('span', {}, p.steps[j - 1].label), ' → ') : null,
        h('span', { class: d.endpoints.includes(name) ? 'path-endpoint' : 'path-person' }, name)])),
      h('span', { class: 'path-length' }, `${p.steps.length} bước`));
    list.append(h('li', {}, button));
  });
}

async function openEntity(name) {
  if (location.hash === '#toan-canh') location.hash = '#hoi-dap';
  openCanvas();
  if (S.canvasEntity === name) return;
  S.canvasEntity = name;
  setCanvas(name, h('div', { class: 'loading' }, 'Đang tải chân dung…'), { back: true });
  const d = await api('/api/entity?name=' + encodeURIComponent(name));
  if (S.canvasEntity !== name) return;
  if (!d.ok) { setCanvas(name, h('div', { class: 'empty-graph' }, d.message || 'Không tải được.'), { back: true }); return; }
  const p = d.position, dv = d.derived || {};
  const tile = (label, value, sub, hi) => h('div', { class: 'tile' }, h('dt', {}, label), h('dd', {}, value, sub ? h('small', { class: hi ? 'hi' : '' }, sub) : null));
  let tiles;
  if (d.is_club) {
    tiles = [tile('Người từng thi đấu', int(dv.players)), tile('Quan hệ trích từ báo', int(d.relations.length)),
      tile('Chuyển nhượng đi', int(dv.flow_out), 'CLB đích'), tile('Chuyển nhượng đến', int(dv.flow_in), 'CLB nguồn'),
      tile('Lượt nhắc trong báo', int(d.relations.reduce((s, r) => s + (r.evidence || 0), 0)))];
  } else if (p) {
    const n = int(p.people_in_network);
    tiles = [tile('Đồng đội', int(p.degree), `hạng ${int(p.degree_rank)}/${n}`), tile('PageRank', dec(p.pagerank, 5), `hạng ${int(p.pagerank_rank)}/${n}`),
      tile('Chỉ số lõi k', int(p.core), p.in_main_core ? 'thuộc lõi chính' : `k lớn nhất ${p.k_max}`, p.in_main_core),
      tile('Cộng đồng', p.community ? `#${p.community.index}` : '—', p.community ? `${int(p.community.size)} người` : null),
      tile('HLV từng dẫn dắt', int(dv.coaches), `học trò ${int(dv.players_coached)}`)];
  } else {
    tiles = [tile('Quan hệ trích từ báo', int(d.relations.length)), tile('HLV từng dẫn dắt', int(dv.coaches)), tile('Học trò', int(dv.players_coached))];
  }
  const graph = h('div', { class: 'p-graph' });
  const relRows = d.relations.map(r => h('li', {},
    h('span', { class: 'rel' }, r.outgoing ? r.label : `${r.label} (bị)`),
    h('span', { class: 'other' }, glyph(r.other_kind), entButton(r.other, r.other_kind)),
    h('span', { class: 'when', title: `${r.evidence} lần được báo nhắc` },
      years(r.first_seen, r.last_seen) + ` · ${int(r.evidence ?? 0)} lượt`)));
  const nucleus = p && p.community ? p.community.nucleus : null;
  const portrait = h('div', { class: 'portrait fade' },
    h('div', { class: 'kind-line' }, glyph(d.kind), d.roles && d.roles.length ? d.roles.map(r => KIND_VI[r]).join(' · ') : KIND_VI[d.kind]),
    h('h2', {}, d.name),
    h('p', { class: 'p-meta' },
      d.qid ? h('a', { href: `https://www.wikidata.org/wiki/${d.qid}`, target: '_blank', rel: 'noopener' }, `Wikidata ${d.qid}`) : 'Chưa có mã Wikidata',
      d.aliases.length ? ` · Tên khác: ${d.aliases.join(', ')}` : ''),
    h('dl', { class: 'tiles' }, tiles),
    !d.is_club && !p ? h('p', { class: 'note' }, 'Nhân vật này không nằm trong mạng đồng đội (Wikidata thiếu mốc thời gian sự nghiệp).') : null,
    graph, legend(d.graph),
    nucleus ? h('section', { class: 'p-section' }, h('h4', {}, 'Hạt nhân cộng đồng'),
      h('p', {}, `Lõi k = ${nucleus.k} bên trong cộng đồng #${p.community.index}, gồm ${int(nucleus.size)} người. Tiêu biểu:`),
      h('div', { class: 'people', style: 'margin-top:10px' }, nucleus.members.map(m => chip(m, 'Player')))) : null,
    h('section', { class: 'p-section' }, h('h4', {}, `Quan hệ trích từ báo chí · ${int(d.relations.length)}`),
      d.relations.length ? h('ul', { class: 'rel-list' }, relRows) : h('p', {}, 'Chưa có quan hệ nào được trích từ báo.')),
    h('section', { class: 'p-section' }, h('h4', {}, d.evidence.some(e => e.quote) ? 'Bằng chứng mới nhất' : 'Bài báo nguồn mới nhất'),
      d.evidence.length ? h('ul', { class: 'rel-list' }, d.evidence.map(e => h('li', {},
        // The published dataset keeps source links but not evidence sentences (copyright): show the article title then.
        h('span', { class: 'rel' }, e.label), h('span', {}, h('strong', {}, e.other),
          e.quote ? h('span', { class: 'quote' }, `“${e.quote}”`) : h('span', { class: 'quote' }, e.title || '')),
        h('a', { class: 'when', href: e.url, target: '_blank', rel: 'noopener' }, (e.published || '').slice(0, 10) + ' ↗'))))
        : h('p', {}, 'Dữ liệu đang nạp không kèm câu trích dẫn từ báo (bộ dữ liệu công bố chỉ giữ link bài).')));
  setCanvas(d.is_club ? 'Chân dung CLB' : 'Chân dung nhân vật', portrait, { back: true });
  await document.fonts.ready;
  drawGraph(graph, d.graph, { onNode: n => n !== d.name && openEntity(n) });
}

// ------------------------------------------------------------------ asking (chat thread)
const input = $('#question');
function autosize() {
  input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 160) + 'px';
  // While an answer is coming, the send button is the stop button.
  const send = $('#send');
  send.classList.toggle('stop', S.busy);
  send.setAttribute('aria-label', S.busy ? 'Dừng chờ câu trả lời' : 'Gửi câu hỏi');
  send.title = S.busy ? 'Dừng' : '';
  send.innerHTML = S.busy ? ICON.stop : ICON.send;
  send.disabled = !S.busy && !input.value.trim();
}
input.addEventListener('input', autosize);
input.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!S.busy) $('#composer').requestSubmit(); }
});
$('#composer').addEventListener('submit', e => {
  e.preventDefault();
  if (S.busy) { if (S.abort) S.abort.abort(); return; }
  submit(input.value);
});

const ROUTE_VI = { lookup: 'Tra cứu quan hệ trên đồ thị', analytics: 'Công cụ phân tích mạng', planner: 'Lập kế hoạch truy vấn nhiều bước',
  compare: 'So sánh bằng phép đếm trên đồ thị', why: 'Tra quan hệ và bài báo nguồn',
  global: 'Câu hỏi toàn mạng: tóm tắt cộng đồng (GraphRAG)', compound: 'Câu hỏi ghép: trả lời từng phần' };
const CHECKS = [['V1', 'Dùng đủ thực thể'], ['V2', 'Vai trò khớp'], ['V3', 'Có quan hệ được hỏi'], ['V5', 'Đúng loại đáp án'], ['V4', 'Có kết quả']];

const svg = markup => { const t = document.createElement('template'); t.innerHTML = markup.trim(); return t.content.firstChild; };
const ICON = {
  send: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 15.5V4.5M5 9.5l5-5 5 5"/></svg>',
  stop: '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="6" y="6" width="8" height="8" rx="1.5"/></svg>',
  chevron: '<svg class="chev" viewBox="0 0 20 20" aria-hidden="true"><path d="m8 5.5 4.5 4.5L8 14.5"/></svg>',
  copy: '<svg viewBox="0 0 20 20" aria-hidden="true"><rect x="7" y="7" width="9.5" height="9.5" rx="2"/><path d="M13 7V5.5A1.5 1.5 0 0 0 11.5 4h-6A1.5 1.5 0 0 0 4 5.5v6A1.5 1.5 0 0 0 5.5 13H7"/></svg>',
  check: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m5 10.5 3.2 3L15 6.5"/></svg>',
  retry: '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.8 11.5A6 6 0 1 1 14.2 5.8"/><path d="M15.5 3v3.4h-3.4"/></svg>',
  graph: '<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="5" cy="14.5" r="2"/><circle cx="15" cy="14.5" r="2"/><circle cx="10" cy="5" r="2"/><path d="m6 12.7 3-5.9M14 12.7l-3-5.9M7 14.5h6"/></svg>',
};

function setEmpty(empty) {
  const thread = $('#thread');
  if (empty) thread.setAttribute('data-empty', ''); else thread.removeAttribute('data-empty');
}
const CONVERSATION_CONTROLS = ['newConversation', 'newConversationMini'];
const explained = r => Boolean(r.plan || r.tool || (r.communities || []).length);
const reasonSummary = r => ['Cách tìm ra câu trả lời', ROUTE_VI[r.route], r.seconds != null ? `${dec(r.seconds, 1)} giây` : null].filter(Boolean).join(' · ');

// The answer, preceded by one event per stage as the server reaches it (newline-delimited JSON).
async function askStream(body, onStage, signal) {
  const res = await fetch('/api/ask/stream', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body), signal });
  if (!res.ok || !res.body) return api('/api/ask', body);
  const reader = res.body.getReader(), decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    let nl;
    while ((nl = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, nl).trim(); buffer = buffer.slice(nl + 1);
      if (!line) continue;
      const event = JSON.parse(line);
      if (event.stage) onStage(event);
      if (event.result) {
        const r = event.result;
        if (event.status === 200) return r;
        return { ok: false, ...r, message: r.message || (typeof r.detail === 'string' ? r.detail : 'Yêu cầu chưa hợp lệ, bạn thử lại nhé.') };
      }
    }
    if (done) return { ok: false, message: 'Kết nối tới máy chủ bị ngắt giữa chừng.' };
  }
}

async function submit(raw) {
  await S.ready;
  const question = (raw || '').trim();
  if (!question || S.busy) return;
  S.busy = true;
  for (const id of CONVERSATION_CONTROLS) $('#' + id).disabled = true;
  input.value = ''; autosize();
  setEmpty(false);
  const turn = { question };

  // While the assistant works: a progress rule, the stage the server reports and a timer.
  const timer = h('span', { class: 'timer' }, '0,0 giây');
  const stage = h('span', {}, 'Mình đang xem lại ngữ cảnh và tìm thông tin…');
  const ai = h('div', { class: 'msg-ai' }, h('div', { class: 'thinking', role: 'status' },
    h('div', { class: 'progress' }), h('div', { class: 'thinking-line' }, stage, timer)));
  const el = h('article', { class: 'turn' }, h('div', { class: 'msg-user' }, h('div', { class: 'bubble' }, question)), ai);
  $('#turns').append(el);
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const t0 = performance.now();
  const tick = setInterval(() => { timer.textContent = dec((performance.now() - t0) / 1000, 1) + ' giây'; }, 100);

  S.abort = new AbortController();
  autosize();
  let res;
  try {
    res = await askStream({ question, conversation_id: S.conversation }, e => { stage.textContent = e.label; }, S.abort.signal);
  } catch (error) {
    clearInterval(tick);
    if (error.name !== 'AbortError') res = { ok: false, message: 'Không kết nối được máy chủ ứng dụng.' };
    else {
      ai.replaceChildren(h('p', { class: 'stopped' }, 'Đã dừng chờ. Câu hỏi vẫn được xử lý xong và lưu vào cuộc trò chuyện, mở lại cuộc trò chuyện để xem câu trả lời.'),
        actions(turn));
      return done();
    }
  }
  clearInterval(tick);
  Object.assign(turn, res);
  if (res.model_unavailable) refreshStatus();
  if (!res.ok) {
    const answer = res.answer ? renderAnswer(res) : null;
    ai.replaceChildren(answer || errorBox('Mình chưa nhận được câu trả lời', res.message), actions(turn, answer));
    if (res.stage === 'model') refreshStatus();
    return done();
  }
  S.turns.push(turn); memoryHint(res.memory);
  const answer = renderAnswer(turn);
  ai.replaceChildren(...[explained(turn) ? reasoning(turn, reasonSummary(turn)) : null, answer, actions(turn, answer)].filter(Boolean));
  await listConversations();
  done();
  if (wide.matches && turn.path_diagram) showAnswerGraph(turn);

  function done() { S.busy = false; S.abort = null; autosize(); for (const id of CONVERSATION_CONTROLS) $('#' + id).disabled = false; input.focus(); }
}

const errorBox = (title, message) => h('div', { class: 'error' }, h('strong', {}, title + '. '), message || '');
const notes = list => (list || []).map(n => h('p', { class: 'note' }, n));

// "How the answer was found": the pipeline's steps, collapsed into one line above the answer.
function reasoning(r, summary) {
  const panel = h('div', { class: 'reason-panel', hidden: true }, renderSteps(r));
  const head = h('button', { type: 'button', class: 'reason-head', 'aria-expanded': 'false' }, h('span', { class: 'text' }, summary), svg(ICON.chevron));
  head.addEventListener('click', () => {
    const open = head.getAttribute('aria-expanded') === 'true';
    head.setAttribute('aria-expanded', String(!open)); panel.hidden = open;
  });
  return h('div', { class: 'reason' }, head, panel);
}

// Icon row under an answer: copy, ask again, open the answer's subgraph.
function actions(turn, answer) {
  const row = h('div', { class: 'msg-actions' });
  if (answer) {
    const copy = h('button', { type: 'button', class: 'act', title: 'Sao chép câu trả lời', 'aria-label': 'Sao chép câu trả lời', html: ICON.copy });
    copy.addEventListener('click', async () => {
      await navigator.clipboard.writeText(answer.innerText.trim());
      copy.innerHTML = ICON.check; setTimeout(() => { copy.innerHTML = ICON.copy; }, 1400);
    });
    row.append(copy);
  }
  row.append(h('button', { type: 'button', class: 'act', title: 'Hỏi lại', 'aria-label': 'Hỏi lại câu này', html: ICON.retry, onclick: () => submit(turn.question) }));
  if (turn.graph && turn.graph.edges && turn.graph.edges.length)
    row.append(h('button', { type: 'button', class: 'act', title: 'Xem đồ thị con của câu trả lời', html: ICON.graph, onclick: () => showAnswerGraph(turn) }, turn.path_diagram ? 'Sơ đồ đường đi' : 'Đồ thị con'));
  return row;
}

function renderAnswer(r) {
  if (r.answer_mode) {
    const box = h('div', { class: 'answer conversational' });
    box.insertAdjacentHTML('beforeend', md(r.answer || r.message || 'Bạn có thể nói rõ hơn một chút không?'));
    if ((r.choices || []).length) box.append(h('div', { class: 'followups' }, r.choices.map(c => h('button', { type: 'button', class: 'chip', onclick: () => submit(c) }, c))));
    const sources = (r.sources || []).filter(s => /^https?:\/\//.test(s.url || ''));
    if (sources.length) box.append(h('details', { class: 'answer-details' }, h('summary', {}, `Nguồn tham khảo · ${sources.length}`),
      h('ol', { class: 'answer-sources' }, sources.map(s => h('li', {}, h('a', { href: s.url, target: '_blank', rel: 'noopener' }, `Nguồn ${s.id}`), s.quote ? h('p', {}, s.quote) : null)))));
    if ((r.rows || []).length || (r.packets || []).length || r.route === 'global') box.append(h('details', { class: 'answer-details' },
      h('summary', {}, 'Xem dữ liệu và bằng chứng'), renderStructuredAnswer(r)));
    if ((r.followups || []).length) box.append(h('div', { class: 'followups' }, r.followups.map(q => h('button', { type: 'button', class: 'followup', onclick: () => submit(q) }, q))));
    return box;
  }
  return renderStructuredAnswer(r);
}

function renderStructuredAnswer(r) {
  const box = h('div', { class: 'answer' });
  if (r.route === 'compound')
    return h('div', { class: 'answer' }, (r.parts || []).map(p => h('section', { class: 'part' }, h('h3', { class: 'part-q' }, p.question),
      p.ok ? [reasoning(p, 'Cách tìm ra phần này'), renderAnswer(p)] : errorBox('Chưa trả lời được', p.message))));
  if (r.route === 'global') {
    // GraphRAG global search: the model writes only from the community summaries listed below and cites them.
    box.insertAdjacentHTML('beforeend', md(r.answer || ''));
    box.append(h('ol', { class: 'communities' }, (r.communities || []).map(c => h('li', {},
      h('span', { class: 'cid' }, c.id),
      h('div', {}, h('strong', {}, c.title), h('span', { class: 'size' }, ` · ${int(c.size)} người`), h('p', {}, `Hạt nhân k = ${c.nucleus_k}: ${int(c.nucleus_size)} người. Một số thành viên:`),
        h('div', { class: 'people' }, c.nucleus.map(n => chip(n, 'Player'))))))));
    return box;
  }
  if (r.tool) return renderTool(r, box);
  const packets = r.packets || [];
  const isCount = packets.length === 1 && packets[0].data && packets[0].data.count != null && !packets[0].data.name;
  if (isCount) {
    box.append(h('div', { class: 'big-count' }, h('b', {}, int(packets[0].data.count)), h('span', {}, 'kết quả khớp trong đồ thị')));
    return box;
  }
  if (!packets.length) {
    box.append(h('p', { class: 'lead' }, 'Không tìm thấy dữ liệu phù hợp trong đồ thị. Điều này không chứng minh sự việc chưa từng xảy ra.'));
    return box;
  }
  const kinds = r.graph ? Object.fromEntries(r.graph.nodes.map(n => [n.id, n.kind])) : {};
  const shown = packets.length, total = r.total && r.total > shown ? r.total : shown;
  box.append(h('p', { class: 'lead' }, total > shown ? `${int(total)} kết quả, hiển thị ${shown} đầu tiên theo thứ tự tên.` : `${int(shown)} kết quả.`));
  box.append(h('ol', { class: 'results' }, packets.map((p, i) => {
    const d = p.data || {};
    const sources = (p.sources || []).map(s => s.url
      ? h('span', {}, h('a', { href: s.url, target: '_blank', rel: 'noopener' }, 'Bài báo nguồn ↗'), s.quote ? h('span', { class: 'quote' }, `“${s.quote}”`) : null)
      : s.kind === 'derived' ? h('span', {}, 'Suy ra từ Wikidata qua đồng đội ', s.witnesses.map((w, j) => [j ? ', ' : '', entButton(w.teammate)]))
      : null);
    return h('li', {},
      h('span', { class: 'idx' }, String(i + 1).padStart(2, '0')),
      h('span', { class: 'name' }, glyph(kinds[d.name]), d.name ? entButton(d.name) : 'Số lượng'),
      h('span', { class: 'value' }, d.count != null ? int(d.count) : d.score != null ? dec(d.score, 5) : ''),
      sources.length ? h('span', { class: 'src' }, sources) : null);
  })));
  if (r.packets.some(p => p.provenance_kind && p.provenance_kind !== 'direct'))
    box.append(h('p', { class: 'more' }, 'Kết quả được suy ra qua nhiều bước trên đồ thị; đường đi được vẽ ở khung đồ thị.'));
  return box;
}

function renderTool(r, box) {
  const rows = r.rows || [];
  const kinds = r.graph ? Object.fromEntries(r.graph.nodes.map(n => [n.id, n.kind])) : {};
  const list = (valueOf) => h('ol', { class: 'results' }, rows.map((row, i) => h('li', {},
    h('span', { class: 'idx' }, String(i + 1).padStart(2, '0')),
    h('span', { class: 'name' }, glyph(kinds[row.name] || (r.tool === 'top_clubs' ? 'Club' : 'Player')), entButton(row.name)),
    h('span', { class: 'value' }, valueOf(row)))));
  if (!rows.length) { box.append(h('p', { class: 'lead' }, r.answer)); return box; }
  switch (r.tool) {
    case 'filter_by_count': {
      const unit = { clubs_played_for: 'CLB từng thi đấu', clubs_managed: 'CLB từng dẫn dắt',
        players_at_club: 'cầu thủ từng thi đấu', players_coached: 'cầu thủ từng huấn luyện', teammates: 'đồng đội' }[r.args.metric];
      if (r.args.count_only) {
        box.append(h('div', { class: 'big-count' }, h('b', {}, int(r.total)), h('span', {}, 'thực thể đáp ứng điều kiện trong dữ liệu')));
      } else {
        box.append(h('p', { class: 'lead' }, `${int(r.total)} kết quả trong dữ liệu; hiển thị ${int(rows.length)} theo số lượng giảm dần.`),
          list(row => `${int(row.count)} ${unit}`),
          h('details', { class: 'answer-details' }, h('summary', {}, 'Các tên được dùng để tính số lượng'),
            h('ul', {}, rows.map(row => h('li', {}, h('strong', {}, row.name), ': ', (row.related_names || []).join(', '))))));
      }
      break;
    }
    case 'path_between':
      box.append(h('p', { class: 'lead' }, `Chuỗi đồng đội ngắn nhất: ${rows.length - 1} bước.`),
        h('div', { class: 'people', style: 'align-items:center;gap:8px' }, rows.map((row, i) => [i ? h('span', { style: 'color:var(--ink-3)' }, '→') : null, chip(row.name, kinds[row.name] || 'Player')])),
        h('p', { class: 'more' }, 'Mỗi mũi tên là một cặp từng thi đấu cùng CLB trong cùng giai đoạn, suy ra từ mốc sự nghiệp trên Wikidata.'));
      break;
    case 'count_players':
      box.append(h('div', { class: 'big-count' }, h('b', {}, int(rows[0].count)), h('span', {}, `người từng thi đấu cho ${r.args.club} được ghi nhận trong đồ thị`)));
      break;
    case 'pagerank_teammates':
      box.append(h('p', { class: 'lead' }, 'Xếp hạng PageRank trên mạng đồng đội (α = 0,85).'), list(row => dec(row.score, 5)));
      break;
    case 'top_clubs':
      box.append(h('p', { class: 'lead' }, 'CLB có nhiều người từng thi đấu nhất trong đồ thị.'), list(row => `${int(row.count)} người`));
      break;
    case 'network_core':
      box.append(h('p', { class: 'lead' }, `Lõi trong cùng của mạng đồng đội là ${rows[0].count}-core: mỗi người trong đó có ít nhất ${rows[0].count} đồng đội cũng thuộc lõi. Tiêu biểu theo số đồng đội:`),
        h('div', { class: 'people', style: 'margin-top:12px' }, rows.map(row => chip(row.name, kinds[row.name] || 'Player'))));
      break;
    case 'community_nucleus':
      box.append(h('p', { class: 'lead' }, `${r.args.person} thuộc một cộng đồng Leiden. Hạt nhân của cộng đồng (lõi k bên trong nhóm):`), list(row => `${int(row.count)} đồng đội trong nhóm`));
      break;
    default:
      box.insertAdjacentHTML('beforeend', md(r.answer));
  }
  return box;
}

function renderSteps(r) {
  const params = r.params || {};
  const items = [];
  const step = (title, ...content) => items.push(h('li', { 'data-n': String(items.length + 1).padStart(2, '0') }, h('h4', {}, title), ...content));
  if (r.resolved_question && r.resolved_question !== r.question) step('Hiểu câu hỏi theo ngữ cảnh', h('p', {}, r.resolved_question));
  step('Nhận diện thực thể', (r.entities || []).length ? h('div', { class: 'people' }, r.entities.map(e => chip(e.name, e.kind))) : h('p', {}, 'Không có tên riêng: câu hỏi về toàn mạng.'));
  step('Chọn hướng xử lý', h('p', {}, ROUTE_VI[r.route] + (r.tool ? `: công cụ ${r.tool}` : '') + '.'));
  if (r.communities && r.communities.length)
    step('Truy xuất tóm tắt cộng đồng', h('p', {}, `${r.communities.length} cộng đồng Leiden liên quan: ${r.communities.map(c => `${c.id} ${c.title}`).join('; ')}. ` +
      'Mỗi bản tóm tắt được Qwen3-4B viết từ bảng số liệu tính trên đồ thị; câu trả lời chỉ dùng các bản tóm tắt này và trích dẫn chúng.'));
  if (r.tool) {
    step('Tính toán', h('p', {}, 'Mô hình chỉ chọn công cụ và tham số; Neo4j hoặc NetworkX tính kết quả, không chạy mã do mô hình sinh ra.'),
      h('div', { class: 'code' }, h('pre', {}, `${r.tool}(${Object.entries(r.args || {}).map(([k, v]) => `${k}="${v}"`).join(', ')})`)));
  }
  if (r.plan) {
    let prev = null;
    step('Kế hoạch theo bước nhảy', h('ul', { class: 'hops' }, (r.trace || []).map(t => {
      const start = t.from !== prev ? params[t.from] || t.from : '↳';
      prev = t.from;
      return h('li', {}, h('code', {}, t.hop), h('span', {}, `${start} → ${t.meaning}: `, h('span', { class: 'n' }, int(t.count)), ' thực thể',
        t.sample && t.sample.length ? h('span', { style: 'color:var(--ink-3)' }, `, ví dụ ${t.sample.slice(0, 3).join(', ')}`) : null));
    })));
    const bad = new Set((r.checks || []).map(c => c.slice(0, 2)));
    step('Kiểm tra tự động',
      h('ul', { class: 'checks' }, CHECKS.map(([code, label]) => h('li', { class: bad.has(code) ? 'warn' : '' }, bad.has(code) ? `${label}: ${r.check_labels[code]}` : label))),
      r.escalated ? h('p', { style: 'margin-top:8px' }, `Kế hoạch nhanh bị cảnh báo (${r.fast_problems.map(p => r.check_labels[p.slice(0, 2)] || p).join('; ')}) nên hệ thống lập lại kế hoạch bằng chế độ suy nghĩ.`) : null);
    const copy = h('button', { type: 'button', class: 'ghost copy' }, 'Sao chép');
    copy.addEventListener('click', async () => { await navigator.clipboard.writeText(r.query || ''); copy.textContent = 'Đã chép'; setTimeout(() => { copy.textContent = 'Sao chép'; }, 1400); });
    step('Truy vấn Cypher được biên dịch từ kế hoạch', h('div', { class: 'code' }, h('pre', {}, r.query || ''), copy),
      h('p', { style: 'margin-top:8px;color:var(--ink-3);font-size:13px' }, `${r.model_calls} lần gọi mô hình${r.thinking ? ', có chế độ suy nghĩ' : ''}${r.seconds != null ? ` · ${dec(r.seconds, 1)} giây` : ''}.`));
  }
  if ((r.timings || []).length)
    step('Thời gian xử lý', h('p', {}, r.timings.filter(t => t.seconds >= 0.1)
      .map(t => `${STAGE_SHORT[t.stage] || t.stage} ${dec(t.seconds, 1)} giây`).join(' · ') + '.'));
  return h('ol', { class: 'steps' }, items);
}
const STAGE_SHORT = { context: 'Đọc ngữ cảnh', linking: 'Nhận diện tên', planning: 'Lập kế hoạch', rethinking: 'Suy nghĩ lại',
  analytics: 'Tính toán', communities: 'Đọc tóm tắt cộng đồng', evidence: 'Lấy bằng chứng', writing: 'Viết câu trả lời' };

// ------------------------------------------------------------------ overview
const ALGO_VI = { louvain: 'Louvain', leiden: 'Leiden', label_propagation: 'Label propagation' };

function bars(rows, { max, cls = '', value = r => int(r.n), tipHtml } = {}) {
  const top = max || Math.max(...rows.map(r => r.n));
  return h('ul', { class: 'bars' }, rows.map(r => {
    const li = h('li', { tabindex: '0', 'aria-label': `${r.label}: ${value(r)}` },
      h('span', { class: 'lab' }, r.label),
      h('span', { class: 'track' }, h('span', { class: `fill ${r.cls || cls}`, style: `width:${Math.max(0.3, (r.n / top) * 88)}%` }), h('span', { class: 'val' }, value(r))));
    if (tipHtml) {
      li.addEventListener('mousemove', e => showTip(tipHtml(r), e.clientX, e.clientY));
      li.addEventListener('mouseleave', hideTip);
      li.addEventListener('focus', () => { const b = li.getBoundingClientRect(); showTip(tipHtml(r), b.left + 160, b.top); });
      li.addEventListener('blur', hideTip);
    }
    return li;
  }));
}

async function renderOverview() {
  const root = $('#overview');
  root.replaceChildren(h('div', { class: 'loading', style: 'height:50vh' }, 'Đang tải số liệu…'));
  const d = await api('/api/overview');
  if (!d.summary) { root.replaceChildren(errorBox('Không tải được số liệu', d.message)); return; }
  S.overviewDone = true;
  const s = d.summary, k = s.kinds;
  const news = s.relations.filter(r => !r.derived);
  const derived = s.relations.filter(r => r.derived);
  const section = (title, caption, ...content) => h('section', { class: 'ov-section' }, h('header', {}, h('h2', {}, title), caption ? h('p', {}, caption) : null), h('div', {}, ...content));

  const parts = [
    h('div', { class: 'ov-head reveal' },
      h('div', {}, h('p', { class: 'eyebrow' }, `Toàn cảnh · graph ${s.run}`), h('div', { class: 'hero-figure' }, int(s.nodes)),
        h('p', { class: 'hero-label' }, `nhân vật: ${int(k.players)} cầu thủ, ${int(k.coaches)} HLV, ${int(k.agents)} người đại diện và ${int(k.clubs)} CLB.`)),
      h('p', { class: 'lede' }, 'Mỗi cạnh trích từ báo đều gắn bài báo nguồn. Các mạng đồng đội, cầu thủ–HLV và dòng chuyển nhượng được suy ra từ mốc sự nghiệp trên Wikidata và đếm riêng.')),
    h('dl', { class: 'stat-row' },
      h('div', { class: 'stat' }, h('dt', {}, 'Quan hệ trích từ báo'), h('dd', {}, int(s.news_edges))),
      h('div', { class: 'stat' }, h('dt', {}, 'Bài báo nguồn'), h('dd', {}, int(s.articles))),
      h('div', { class: 'stat' }, h('dt', {}, 'Quan hệ suy diễn'), h('dd', {}, int(s.edges - s.news_edges))),
      h('div', { class: 'stat' }, h('dt', {}, 'Giai đoạn bài báo'), h('dd', {}, `${s.years[0]}–${s.years[1]}`))),
    section('Quan hệ trích từ báo chí', `${news.length} loại quan hệ, ${int(s.news_edges)} cạnh. Rê chuột lên từng thanh để xem tỷ trọng.`,
      bars(news.map(r => ({ ...r, label: r.label })), { tipHtml: r => `<b>${escapeHtml(r.label)}</b><br>${int(r.n)} cạnh · ${dec(100 * r.n / s.news_edges, 1)}%` }),
      h('p', { class: 'more', style: 'margin-top:18px' }, 'Suy diễn từ Wikidata, đếm riêng: ' + derived.map(r => `${r.label} ${int(r.n)}`).join(' · ') + '.')),
  ];

  if (d.small_world) {
    const w = d.small_world;
    const pair = (title, real, rand, digits) => h('div', {}, h('h3', {}, title),
      bars([{ label: 'Mạng thật', n: real }, { label: 'Ngẫu nhiên', n: rand, cls: 'base' }], { value: r => dec(r.n, digits),
        tipHtml: r => `<b>${title}</b><br>${r.label}: ${dec(r.n, digits)}` }));
    parts.push(section('Mạng đồng đội là một thế giới nhỏ',
      `${int(w.nodes)} người, ${int(w.edges)} cạnh, bậc trung bình ${dec(w.average_degree, 1)}. So với mạng ngẫu nhiên cùng kích thước: đường đi gần như ngắn bằng, nhưng phân cụm dày hơn nhiều lần.`,
      h('div', { class: 'compare' }, pair('Độ dài đường đi trung bình L', w.L, w.L_random, 3), pair('Hệ số phân cụm C', w.C, w.C_random, 3)),
      h('div', { class: 'key' }, h('span', {}, h('i'), 'Mạng đồng đội'), h('span', {}, h('i', { class: 'base' }), 'Mạng ngẫu nhiên cùng số nút và cạnh')),
      h('div', { class: 'figures' },
        h('div', {}, h('b', {}, dec(w.sigma, 2)), h('span', {}, 'σ (sigma): lớn hơn 1 là thế giới nhỏ')),
        h('div', {}, h('b', {}, dec(w.omega_approx, 3)), h('span', {}, 'ω xấp xỉ: gần 0 là thế giới nhỏ')))));
  }
  if (d.communities.length) {
    parts.push(section('Cộng đồng', 'Ba thuật toán phát hiện cộng đồng trên mạng đồng đội. NMI đo mức trùng với CLB chính của từng người.',
      h('table', { class: 'data' }, h('thead', {}, h('tr', {}, h('th', {}, 'Thuật toán'), h('th', { class: 'num' }, 'Số cộng đồng'), h('th', { class: 'num' }, 'Modularity'), h('th', { class: 'num' }, 'NMI với CLB chính'))),
        h('tbody', {}, d.communities.map(c => h('tr', {}, h('td', {}, ALGO_VI[c.name] || c.name), h('td', { class: 'num' }, int(c.communities)),
          h('td', { class: 'num' }, dec(c.modularity, 3)), h('td', { class: 'num' }, dec(c.nmi_with_main_club, 3))))))));
  }
  if (d.core) {
    const c = d.core;
    parts.push(section('Lõi mạng và hạt nhân cộng đồng', `Lõi chính là ${c.k_max}-core: mỗi người trong đó có ít nhất ${c.k_max} đồng đội cũng thuộc lõi. Mỗi cộng đồng Leiden có hạt nhân riêng.`,
      h('div', { class: 'figures', style: 'margin:0 0 28px' },
        h('div', {}, h('b', {}, int(c.k_max)), h('span', {}, 'k lớn nhất')),
        h('div', {}, h('b', {}, int(c.main_core.size)), h('span', {}, 'người trong lõi chính')),
        h('div', {}, h('b', {}, dec(c.main_core.density, 3)), h('span', {}, 'mật độ lõi chính')),
        c.spearman != null ? h('div', {}, h('b', {}, dec(c.spearman, 3)), h('span', {}, 'Spearman(lõi, bậc)')) : null),
      h('table', { class: 'data' }, h('thead', {}, h('tr', {}, h('th', {}, '#'), h('th', { class: 'num' }, 'Kích thước'), h('th', { class: 'num' }, 'k hạt nhân'), h('th', {}, 'CLB chính'), h('th', {}, 'Tiêu biểu'))),
        h('tbody', {}, c.nuclei.map((n, i) => h('tr', {}, h('td', {}, i + 1), h('td', { class: 'num' }, int(n.size)), h('td', { class: 'num' }, n.k),
          h('td', {}, n.clubs.join(', ')), h('td', {}, n.members.slice(0, 4).map((m, j) => [j ? ', ' : '', entButton(m)]))))))));
  }
  const central = d.central || {};
  if (Object.keys(central).length) {
    const rank = (title, rows, digits) => h('div', {}, h('h3', {}, title), h('ol', {}, (rows || []).slice(0, 10).map(([name, v]) =>
      h('li', {}, entButton(name), h('span', { class: 'v' }, digits ? dec(v, digits) : int(v))))));
    parts.push(section('Nhân vật trung tâm', 'Ba cách đo vị trí trung tâm trong mạng đồng đội. Bấm vào tên để xem chân dung.',
      h('div', { class: 'ranks' }, rank('Số đồng đội', central.degree), rank('PageRank', central.pagerank, 4), rank('Trung gian (betweenness)', central.betweenness_sampled_300_sources, 4))));
  }
  root.replaceChildren(...parts);
}

// ------------------------------------------------------------------ search
const search = $('#search'), searchInput = $('#searchInput'), results = $('#searchResults');
let hits = [], active = 0;
async function openSearch() {
  search.hidden = false; searchInput.value = ''; renderHits(); searchInput.focus();
  if (!S.names) { S.names = await api('/api/names'); renderHits(); }
}
function closeSearch() { search.hidden = true; }
function renderHits() {
  const q = fold(searchInput.value.trim());
  const all = Array.isArray(S.names) ? S.names : [];
  hits = (q ? all.filter(n => n.key.includes(q)).sort((a, b) => (b.key.startsWith(q) - a.key.startsWith(q)) || b.degree - a.degree) : all).slice(0, 8);
  active = 0;
  results.replaceChildren(...(hits.length ? hits.map((n, i) => {
    const li = h('li', { role: 'option', 'aria-selected': String(i === active) }, glyph(n.kind), h('span', {}, n.name), h('span', { class: 'k' }, KIND_VI[n.kind]));
    li.addEventListener('mousemove', () => select(i));
    li.addEventListener('click', () => pick(i));
    return li;
  }) : [h('li', { class: 'none' }, S.names ? 'Không tìm thấy tên này trong đồ thị.' : 'Đang tải danh sách…')]));
}
function select(i) { active = i; [...results.children].forEach((li, j) => li.setAttribute('aria-selected', String(j === i))); }
function pick(i) { const n = hits[i]; if (!n) return; closeSearch(); openEntity(n.name); }
searchInput.addEventListener('input', renderHits);
searchInput.addEventListener('keydown', e => {
  if (e.key === 'ArrowDown') { e.preventDefault(); select(Math.min(active + 1, hits.length - 1)); }
  if (e.key === 'ArrowUp') { e.preventDefault(); select(Math.max(active - 1, 0)); }
  if (e.key === 'Enter') { e.preventDefault(); pick(active); }
});
search.addEventListener('mousedown', e => { if (e.target === search) closeSearch(); });
$('#searchOpen').addEventListener('click', openSearch);
addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openSearch(); }
  if (e.key === 'Escape') { if (!search.hidden) closeSearch(); else if (!wide.matches && $('#view-ask').dataset.sidebar === 'open') setSidebar(false); else if (!wide.matches) $('#view-ask').dataset.canvas = 'closed'; }
});

// ------------------------------------------------------------------ shortest-path page
const pathSearch = { net: null, loading: false, loaded: false, busy: false };
async function loadPathPlayers() {
  if (pathSearch.loaded || pathSearch.loading) return;
  pathSearch.loading = true;
  const names = await api('/api/path/entities');
  pathSearch.loading = false;
  if (!Array.isArray(names)) {
    $('#pathStatus').textContent = names.message || 'Chưa tải được danh sách thực thể.';
    return;
  }
  $('#pathPlayers').replaceChildren(...names.map(name => h('option', { value: name })));
  pathSearch.loaded = true;
  if (!pathSearch.busy && $('#pathResult').hidden) $('#pathStatus').textContent = 'Nhập tên hoặc chọn từ danh sách gợi ý.';
}
$('#pathSwap').addEventListener('click', () => {
  const a = $('#pathStart'), b = $('#pathEnd');
  [a.value, b.value] = [b.value, a.value];
});
$('#pathForm').addEventListener('submit', async event => {
  event.preventDefault();
  if (pathSearch.busy) return;
  pathSearch.busy = true;
  const result = $('#pathResult'), status = $('#pathStatus');
  pathSearch.net?.destroy(); pathSearch.net = null;
  result.replaceChildren(); result.hidden = true;
  const body = { start: $('#pathStart').value.trim(), end: $('#pathEnd').value.trim() };
  const controls = [...$('#pathForm').querySelectorAll('button, input')];
  controls.forEach(control => { control.disabled = true; });
  $('#pathSubmit').textContent = 'Đang tìm…';
  status.textContent = 'Đang tìm đường đi ngắn nhất…';
  try {
    const data = await api('/api/path', body);
    if (!data.ok) { status.textContent = data.message || 'Chưa tìm được đường đi.'; return; }
    $('#pathStart').value = data.start; $('#pathEnd').value = data.end;
    if (!data.found) {
      status.textContent = `Không có đường nối ${data.start} và ${data.end} trong đồ thị hiện có.`;
      return;
    }
    status.textContent = `Đường ngắn nhất có ${data.hops} kết nối, qua ${data.hops - 1} thực thể trung gian.`;
    const names = data.rows.map(row => row.name);
    const graph = h('div', { class: 'path-search-graph', role: 'img', 'aria-label': `Đường đi từ ${data.start} đến ${data.end}` });
    const zoom = h('div', { class: 'path-controls', 'aria-label': 'Điều khiển đồ thị' },
      h('button', { type: 'button', 'aria-label': 'Thu nhỏ', onclick: () => pathSearch.net?.moveTo({ scale: pathSearch.net.getScale() / 1.25 }) }, '−'),
      h('button', { type: 'button', 'aria-label': 'Phóng to', onclick: () => pathSearch.net?.moveTo({ scale: pathSearch.net.getScale() * 1.25 }) }, '+'),
      h('button', { type: 'button', onclick: () => pathSearch.net?.fit({ maxZoomLevel: 1 }) }, 'Vừa khung'));
    result.replaceChildren(h('div', { class: 'path-search-chart' }, graph, zoom),
      h('ol', { class: 'path-search-chain', 'aria-label': 'Thứ tự thực thể trên đường đi' }, names.map((name, i) => h('li', {},
        i ? h('span', { class: 'path-search-relation' }, `${data.steps[i-1].symmetric ? '—' : data.steps[i-1].reverse ? '←' : '→'} ${data.steps[i-1].label} ${data.steps[i-1].symmetric ? '—' : data.steps[i-1].reverse ? '←' : '→'} `) : null, name))),
      legend(data.graph),
      h('p', { class: 'path-note' }, 'Tìm theo số cạnh ít nhất, đi được qua quan hệ theo cả hai chiều. Mũi tên thể hiện chiều quan hệ được lưu trong đồ thị.'));
    result.hidden = false;
    const levels = new Map(names.map((name, i) => [name, i]));
    const payload = { ...data.graph, nodes: data.graph.nodes.map(n => ({ ...n, level: levels.get(n.id) })) };
    await document.fonts.ready;
    pathSearch.net = drawGraph(graph, payload, { pathMode: true, track: false, onNode: null });
  } finally {
    pathSearch.busy = false;
    controls.forEach(control => { control.disabled = false; });
    $('#pathSubmit').textContent = 'Tìm đường đi';
  }
});

// ------------------------------------------------------------------ start
route();
$('#intro').classList.add('reveal');
autosize();
if (wide.matches) openCanvas();
let sidePref; try { sidePref = localStorage.getItem('plg.sidebar'); } catch (_) {}
setSidebar(wide.matches && sidePref === 'open');
S.ready = initConversations();
refreshStatus().then(async () => { await S.ready; if (!S.turns.at(-1)?.path_diagram) showConstellation(); });
input.focus();
