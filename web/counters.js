// 英雄克制（独立页）：左边点英雄（或搜名字回车），右边「它克谁 / 谁克它」，每行对位优势、原始胜率 ± 区间、局数，
// 有机制理由的写一句，点理由看双方的官方原句；点对手的头像跳到那个英雄。地址栏 #英雄id 是看谁（控制面板点格子头像就是这么开的）。
// 数据都在 Python 那边（/api/counters、/api/counters/<id>，domain/counters.py），和选人推荐是同一份统计、同一套算法。
import { getJSON } from './api.js';
import { esc, portrait } from './view.js';

const $ = (sel, el = document) => el.querySelector(sel);
const MIN_OPTS = [500, 1000, 3000, 6000];
const TOP_OPTS = [[12, '前 12'], [25, '前 25'], [999, '全部']];
const ATTRS = [['str', '力量'], ['agi', '敏捷'], ['int', '智力'], ['all', '全才']];

let meta = null;                  // /api/counters：数据说明 + 英雄列表
const H = new Map();              // 英雄 id → {id, name, en, attr, wr, games}
const cache = new Map();          // 英雄 id → rows（这次打开期间数据不会变）
const state = { hero: null, min: 500, top: 12, onlyWhy: false, q: '' };

const fmt = (n) => n.toLocaleString('en-US');
const sign = (v) => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(1);

function showMessage(text, error = false) {
  const f = $('#footer');
  f.textContent = text;
  f.title = text;
  f.classList.toggle('is-error', error);
}

// ---------- 左边：英雄网格 ----------

function drawGrid() {
  const q = state.q;
  const hit = (h) => !q || h.name.toLowerCase().includes(q) || h.en.toLowerCase().includes(q);
  const btn = (h) => `<button class="ct-hb${h.id === state.hero ? ' on' : ''}" data-id="${h.id}" title="${esc(h.name)}（${esc(h.en)}）">
    <img src="${portrait(h.id)}" alt="" loading="lazy"><span>${esc(h.name)}</span></button>`;
  const known = new Set(ATTRS.map(([k]) => k));
  const groups = [...ATTRS, ['', '其他']].map(([k, label]) => {
    const list = meta.heroes.filter((h) => (k ? h.attr === k : !known.has(h.attr)) && hit(h));
    return list.length ? `<div class="ct-attr">${label} · ${list.length}</div>${list.map(btn).join('')}` : '';
  });
  $('#grid').innerHTML = groups.join('') || '<div class="ct-empty">没找到这个英雄</div>';
}

$('#grid').addEventListener('click', (e) => {
  const b = e.target.closest('.ct-hb');
  if (b) go(Number(b.dataset.id));
});
$('#search').addEventListener('input', (e) => { state.q = e.target.value.trim().toLowerCase(); drawGrid(); });
$('#search').addEventListener('keydown', (e) => {
  if (e.key !== 'Enter') return;
  const first = $('#grid .ct-hb');
  if (!first) return;
  e.target.value = state.q = '';              // 选完清掉搜索词，网格回到全部英雄
  if (Number(first.dataset.id) === state.hero) drawGrid();
  else go(Number(first.dataset.id));
});

// ---------- 顶栏：筛选 ----------

function seg(id, opts, key) {
  const el = $(`#${id}`);
  el.innerHTML = opts.map(([v, t]) => `<button data-v="${v}">${t}</button>`).join('');
  el.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    state[key] = Number(b.dataset.v);
    render();
  });
}
seg('seg-min', MIN_OPTS.map((v) => [v, `≥${v >= 1000 ? `${v / 1000}k` : v}`]), 'min');
seg('seg-top', TOP_OPTS, 'top');
$('#only-why').addEventListener('change', (e) => { state.onlyWhy = e.target.checked; render(); });

// ---------- 右边：一个英雄的对位 ----------

const reasons = (list, cls) => list.map((r) => `<div class="ct-r ${cls}">${esc(r.t)}</div>`).join('');
const quotes = (list) => list.map((r) => r.q.map(([who, ab, s]) => `<div><b>${esc(who)} · ${esc(ab)}</b>：${esc(s)}</div>`).join('')).join('');

// side = over：这个英雄克对面，主理由是 good；under：对面克这个英雄，主理由是 bad
function rowHTML(r, side) {
  const h = H.get(r.id);
  const main = side === 'over' ? r.good : r.bad;
  const contra = side === 'over' ? r.bad : r.good;
  const cls = r.adv > 0 ? 'is-good' : 'is-bad';
  const any = main.length || contra.length;
  // 没有机制理由的行不占地方（大多数克制来自节奏 / 对线 / 阵容，原文写不出来，见页面底下「怎么看这些数」）
  const why = reasons(main, side === 'over' ? 'g' : 'b') + reasons(contra, side === 'over' ? 'b' : 'g');
  const noise = Math.abs(r.z) < 2 ? '<span class="ct-noise" title="和期望的差不到 2 个标准误，可能只是运气">误差内</span>' : '';
  return `<div class="ct-row">
    <div class="ct-top">
      <button class="ct-go" data-id="${r.id}" title="看${esc(h.name)}的克制关系"><img src="${portrait(r.id)}" alt=""></button>
      <div><div class="ct-name">${esc(h.name)}${noise}</div>
        <div class="ct-meter"><i class="${cls}" style="width:${Math.min(100, Math.abs(r.adv) / 6 * 100)}%"></i></div></div>
      <div class="ct-num"><div class="ct-pt ${cls}">${sign(r.adv)}</div>
        <div class="ct-wr">${r.wr.toFixed(1)}% ±${r.ci.toFixed(1)} · ${fmt(r.games)} 局</div></div>
    </div>
    ${any ? `<div class="ct-why can-open">${why}</div><div class="ct-q">${quotes(main.concat(contra))}</div>` : ''}
  </div>`;
}

const HELP = `<details class="card ct-help"><summary>怎么看这些数</summary><ul>
  <li><b>点</b>：对位优势，和选人推荐用的是同一套算法——对位胜率先向「按双方自身强度推算的期望」收缩（K = 400 局），再减去这个期望，50% 附近约等于百分点。
    所以它是<b>扣掉英雄自身强弱之后</b>的克制量：原始胜率低于 50% 的对位也可能是正的。</li>
  <li><b>原始胜率 ± 区间</b>：这个对位的实际胜率和 95% 误差。<b>「误差内」</b>= 和期望的差不到 2 个标准误，可能只是运气。</li>
  <li><b>5 点大约是 55 对 45</b>：同水平时值得利用的小优势，不是选了就赢。选人推荐里被克 2.5 点以上就不推荐、克对面核心 3 点以上标「强克」。</li>
  <li><b>机制理由</b>只认几组官方原文写得出的硬对位（闪避、隐身、破坏、技能免疫、多单位、治疗、斩杀），点理由看双方的官方原句。
    <b class="is-good">绿色</b> = 这个英雄机制上压对面，<b class="is-bad">红色</b> = 对面机制上压它。</li>
  <li>没有机制理由 ≠ 数据有错：很多克制来自节奏、对线、阵容，原文里写不出来，这里不编。</li>
</ul></details>`;

function render() {
  document.querySelectorAll('#seg-min button').forEach((b) => b.classList.toggle('on', Number(b.dataset.v) === state.min));
  document.querySelectorAll('#seg-top button').forEach((b) => b.classList.toggle('on', Number(b.dataset.v) === state.top));
  const view = $('#view');
  const h = H.get(state.hero);
  if (!h) {
    view.innerHTML = '<div class="ct-blank">点左边的英雄头像，或者搜名字回车。<br>在控制面板的「当前局面」里点已选英雄的头像，也会直接打开它的克制关系。</div>';
    return;
  }
  const all = cache.get(h.id);
  if (!all) { view.innerHTML = '<div class="ct-blank">正在算…</div>'; return; }
  const rows = all.filter((r) => r.games >= state.min);
  const over = rows.filter((r) => r.adv > 0 && (!state.onlyWhy || r.good.length)).sort((a, b) => b.adv - a.adv);
  const under = rows.filter((r) => r.adv < 0 && (!state.onlyWhy || r.bad.length)).sort((a, b) => a.adv - b.adv);
  const col = (cls, title, note, list, side) => `<div class="card ct-col ${cls}">
    <div class="card-head"><h2>${title}</h2><span class="card-hint">${note} · ${list.length} 个</span></div>
    ${list.slice(0, state.top).map((r) => rowHTML(r, side)).join('') || '<div class="ct-empty">没有符合条件的对位</div>'}
    ${list.length > state.top ? `<div class="ct-more">还有 ${list.length - state.top} 个，上面「显示」切「全部」看</div>` : ''}</div>`;
  view.innerHTML = `
    <div class="ct-head"><img src="${portrait(h.id)}" alt="">
      <div><h1>${esc(h.name)}</h1>
        <div class="ct-meta">自身胜率 <b>${h.wr.toFixed(1)}%</b> · <b>${fmt(h.games)}</b> 局 · 可比对位 <b>${rows.length}</b> 个（每个 ≥${fmt(state.min)} 局）</div></div></div>
    <div class="ct-cols">
      ${col('ct-col-over', `${esc(h.name)} 克谁`, '对面有这些英雄时好打', over, 'over')}
      ${col('ct-col-under', `谁克 ${esc(h.name)}`, '对面有这些英雄时慎选', under, 'under')}
    </div>${HELP}`;
  view.scrollTop = 0;
}

$('#view').addEventListener('click', (e) => {
  const to = e.target.closest('.ct-go');
  if (to) { go(Number(to.dataset.id)); return; }
  const why = e.target.closest('.ct-why.can-open');
  if (why) why.closest('.ct-row').classList.toggle('open');
});

// ---------- 地址栏 ----------

function go(id) {
  if (id === state.hero) return;
  location.hash = String(id);                 // 走 hashchange：窗口的后退能回到上一个英雄
}

async function show(id) {
  state.hero = H.has(id) ? id : null;
  drawGrid();
  render();
  $('#grid .ct-hb.on')?.scrollIntoView({ block: 'nearest' });
  if (state.hero == null || cache.has(id)) return;
  try {
    const res = await getJSON(`/api/counters/${id}`);
    if (!res.ok) { showMessage(res.message, true); return; }
    cache.set(id, res.rows);
  } catch (e) {
    showMessage(`连不上助手：${e.message}`, true);
    return;
  }
  if (state.hero === id) render();
}

window.addEventListener('hashchange', () => show(Number(location.hash.slice(1))));

async function init() {
  let res;
  try {
    res = await getJSON('/api/counters');
  } catch (e) {
    res = { ok: false, message: `连不上助手：${e.message}` };
  }
  if (!res.ok) {
    $('#view').innerHTML = `<div class="ct-blank is-error">${esc(res.message)}</div>`;
    showMessage(res.message, true);
    return;
  }
  meta = res;
  meta.heroes.sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
  meta.heroes.forEach((h) => H.set(h.id, h));
  state.min = meta.min_pair;
  const d = new Date(meta.fetched_at * 1000);
  showMessage(`版本 ${meta.patch || '?'}${meta.kb_patch ? `（技能原文 ${meta.kb_patch}）` : '（还没有知识库，不显示机制理由）'} · ${meta.rank} · 天梯全英雄选择 · `
    + `${fmt(meta.matches)} 局（${meta.since ? '只算当前版本上线以后' : `最近 ${meta.days} 天`}，${d.getMonth() + 1} 月 ${d.getDate()} 日拉的）· 和选人推荐同一份数据`);
  show(Number(location.hash.slice(1)));
}
init();
