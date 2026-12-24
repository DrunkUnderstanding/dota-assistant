// 英雄克制（独立页）：左边点英雄（或搜名字回车），右边「它克谁 / 谁克它」，每行对位优势、原始胜率 ± 区间、局数，
// 有机制理由的写一句，点理由看双方的官方原句；点对手的头像跳到那个英雄。地址栏 #英雄id 是看谁（控制面板点格子头像就是这么开的）。
// 英雄搭配（#pairs 或 #pairs/英雄id）：全组合榜 / 指定英雄的搭档，按加成或实战胜率排序。
// 数据都在 Python 那边（/api/counters、/api/counters/<id>、/api/counters/pairs），和选人推荐是同一份统计、同一套算法。
import { getJSON } from './api.js';
import { esc, portrait, searchHeroes } from './view.js';

const $ = (sel, el = document) => el.querySelector(sel);
const MIN_OPTS = [500, 1000, 3000, 6000];
const PAIR_PAGE_SIZE = 100;
const ALL = 999;
const TOP_OPTS = [[12, '前 12'], [25, '前 25'], [ALL, '全部']];
const ATTRS = [['str', '力量'], ['agi', '敏捷'], ['int', '智力'], ['all', '全才']];

let meta = null;                  // /api/counters：数据说明 + 英雄列表
const H = new Map();              // 英雄 id → {id, name, en, attr, wr, games}
const cache = new Map();          // 英雄 id → rows（这次打开期间数据不会变）
let pairs = null;
let loadError = '';
const state = { hero: null, min: 500, top: 12, onlyWhy: false, q: '', pairs: false, pairMin: 100, sort: 'best' };

const fmt = (n) => n.toLocaleString('en-US');
const sign = (v, digits = 1) => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(digits);

function showMessage(text, error = false) {
  const f = $('#footer');
  f.textContent = text;
  f.title = text;
  f.classList.toggle('is-error', error);
}

function errorView(message) {
  return `<div class="ct-blank"><strong>数据加载失败</strong><span class="is-error">${esc(message)}</span>
    <br><button class="btn primary" data-retry>重试</button></div>`;
}

// ---------- 左边：英雄网格 ----------

function drawGrid() {
  const results = searchHeroes(meta.heroes, state.q);
  const btn = (h) => `<button class="ct-hb${h.id === state.hero ? ' on' : ''}" aria-pressed="${h.id === state.hero}" data-id="${h.id}" title="${esc(h.name)}（${esc(h.en)}）">
    <img src="${portrait(h.id)}" alt="" loading="lazy"><span>${esc(h.name)}</span></button>`;
  const known = new Set(ATTRS.map(([k]) => k));
  const groups = [...ATTRS, ['', '其他']].map(([k, label]) => {
    const list = results.filter((h) => k ? h.attr === k : !known.has(h.attr));
    return list.length ? `<div class="ct-attr">${label} · ${list.length}</div>${list.map(btn).join('')}` : '';
  });
  $('#grid').innerHTML = groups.join('') || '<div class="ct-empty">没找到这个英雄</div>';
}

$('#grid').addEventListener('click', (e) => {
  const b = e.target.closest('.ct-hb');
  if (b) go(Number(b.dataset.id));
});
document.addEventListener('keydown', (e) => {
  if (e.key !== '/' || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || e.target.matches('input, select')) return;
  e.preventDefault();
  $('#search').select();
});
$('#search').addEventListener('input', (e) => {
  state.q = e.target.value.trim().toLowerCase();
  drawGrid();
  $('#grid').scrollTop = 0;
});
$('#search').addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || e.isComposing) return;
  const first = $('#grid .ct-hb');
  if (!first) return;
  e.target.value = state.q = '';              // 选完清掉搜索词，网格回到全部英雄
  if (Number(first.dataset.id) === state.hero) {
    drawGrid();
    $('#grid .ct-hb.on')?.scrollIntoView({ block: 'nearest' });
  }
  else go(Number(first.dataset.id));
});

// ---------- 顶栏：筛选 ----------

function selectButton(button, selected) {
  button.classList.toggle('on', selected);
  button.setAttribute('aria-pressed', String(selected));
}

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
const minOptions = MIN_OPTS.map((v) => [v, `≥${v >= 1000 ? `${v / 1000}k` : v}`]);
seg('seg-min', minOptions, 'min');
seg('seg-pair-min', [[0, '不限'], [100, '≥100'], [250, '≥250'], ...minOptions], 'pairMin');
seg('seg-top', TOP_OPTS, 'top');
$('#only-why').addEventListener('change', (e) => { state.onlyWhy = e.target.checked; render(); });

// ---------- 搭配榜 ----------

$('#vs').addEventListener('click', () => go(state.hero, false));
$('#pairs').addEventListener('click', () => go(state.hero, true));
$('#pair-all').addEventListener('click', () => go(null));
$('#partner').addEventListener('input', render);
function turnPage(step) {
  renderPairs($('#view'), null, Number($('#page').value) + step);
}
$('#prev').addEventListener('click', () => turnPage(-1));
$('#next').addEventListener('click', () => turnPage(1));
$('#page').addEventListener('change', () => turnPage(0));
$('#order').addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  state.sort = b.dataset.sort;
  render();
});

function pairHero(id) {
  const h = H.get(id);
  return `<button class="ct-go ct-pick" data-id="${id}" title="看${esc(h.name)}的搭档 · 自身胜率 ${h.wr.toFixed(1)}%">
    <img src="${portrait(id)}" alt=""><span>${esc(h.name)}</span></button>`;
}

function pairHTML(r, hero) {
  const cls = r.syn > 0 ? 'is-good' : r.syn < 0 ? 'is-bad' : '';
  const names = hero ? pairHero(r.a === hero.id ? r.b : r.a) : `${pairHero(r.a)} + ${pairHero(r.b)}`;
  const note = r.games < 500 ? '<span class="ct-noise ct-rare" title="同队不足 500 局，胜率波动较大">小样本</span>'
    : Math.abs(r.z) < 2 ? '<span class="ct-noise" title="与基准相差不到两个标准误，可能只是波动">误差内</span>' : '';
  return `<tr>
    <td><div class="ct-duo">${names}</div></td>
    <td><div class="ct-effect">
      <span class="ct-pt ${cls}">${sign(r.syn, 2)}</span>
      <div class="ct-meter"><i class="${cls}" style="width:${Math.min(100, Math.abs(r.syn) / 6 * 100)}%"></i></div>
    </div></td>
    <td>${r.wr.toFixed(1)}% ${r.games >= 100 ? `<span class="ct-wr">±${r.ci.toFixed(1)}</span>` : ''}${note}</td>
    <td>${r.expected.toFixed(1)}%</td><td>${fmt(r.games)}</td>
  </tr>`;
}

function renderPairs(view, hero, page = 0) {
  if (!pairs) { view.innerHTML = '<div class="ct-blank">正在算搭配…</div>'; return; }
  const ids = new Set(searchHeroes(meta.heroes, $('#partner').value).map((h) => h.id));
  const rows = pairs.filter(({ a, b, games }) => {
    if (games < state.pairMin) return false;
    if (!hero) return ids.has(a) || ids.has(b);
    return (a === hero.id && ids.has(b)) || (b === hero.id && ids.has(a));
  });
  const compare = { best: (a, b) => b.syn - a.syn, worst: (a, b) => a.syn - b.syn, wr: (a, b) => b.wr - a.wr };
  rows.sort((a, b) => compare[state.sort](a, b) || b.games - a.games);
  // 单英雄一次列完；全榜每次只画一页。筛选、改排序、切英雄都从第一页开始。
  const pages = hero ? 1 : Math.ceil(rows.length / PAIR_PAGE_SIZE);
  $('#pair-pages').hidden = pages <= 1;
  if (pages > 1) {
    $('#page').innerHTML = Array.from({ length: pages }, (_, i) =>
      `<option value="${i}">第 ${i + 1} / ${pages} 页</option>`).join('');
    $('#page').value = String(page);
    $('#prev').disabled = page === 0;
    $('#next').disabled = page === pages - 1;
  }
  const start = page * PAIR_PAGE_SIZE;
  const visible = hero ? rows : rows.slice(start, start + PAIR_PAGE_SIZE);
  view.innerHTML = `
    <div class="ct-head">${hero ? `<img src="${portrait(hero.id)}" alt="">` : ''}
      <div><h1>${hero ? `${esc(hero.name)} 的搭档` : '全英雄组合榜'}</h1>
        <div class="ct-meta">${hero ? `自身胜率 <b>${hero.wr.toFixed(1)}%</b>` : '点左侧英雄，查看谁和他最搭'}
          · 共 <b>${fmt(rows.length)}</b> 组${pages > 1 ? ` · 当前第 ${fmt(start + 1)}–${fmt(start + visible.length)} 组` : ''}
          · ${state.pairMin ? `每组 ≥${fmt(state.pairMin)} 局` : '不限局数'}</div></div>
    </div>
    <details class="card ct-help ct-pair-help">
      <summary>搭配加成：扣除两人自身强度后，同队表现比预期高或低多少点</summary>
      <ul><li>基准胜率由两人的自身强度推算。同队胜率是实际战绩，± 为约 95% 误差范围。「误差内」表示与基准相差不到两个标准误。</li>
      <li>不足 500 局标「小样本」，不足 100 局不显示近似误差。样本越少，计算加成时胜率越向基准靠拢（相当于补 1,100 局基准表现）。50% 附近 1 点约等于 1 个百分点。选人推荐按一半权重计入。</li>
      <li>只统计同队，不区分位置、分路或是否开黑。正加成也可能胜率低于 50%。</li></ul>
    </details>
    ${rows.length ? `<div class="card ct-table"><table>
      <thead><tr><th>${hero ? '搭档' : '同队组合'}</th><th>搭配加成（点）</th><th>同队胜率</th><th>基准胜率</th><th>同队局数</th></tr></thead>
      <tbody>${visible.map((r) => pairHTML(r, hero)).join('')}</tbody>
    </table></div>` : `<div class="ct-empty">没找到符合条件的组合。请检查英雄名${state.pairMin ? '，或把同队局数切换为「不限」' : '；只展示本版本有同队记录的组合'}。</div>`}`;
  view.scrollTop = 0;
}

// ---------- 右边：一个英雄的对位 ----------

const reasons = (list, cls) => list.map((r) => `<span class="ct-r ${cls}">${esc(r.t)}</span>`).join('');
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
    ${any ? `<details class="ct-why"><summary>${why}</summary><div class="ct-q">${quotes(main.concat(contra))}</div></details>` : ''}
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
  document.querySelectorAll('#seg-min button').forEach((b) => selectButton(b, Number(b.dataset.v) === state.min));
  document.querySelectorAll('#seg-pair-min button').forEach((b) => selectButton(b, Number(b.dataset.v) === state.pairMin));
  document.querySelectorAll('#seg-top button').forEach((b) => selectButton(b, Number(b.dataset.v) === state.top));
  document.querySelectorAll('#order button').forEach((b) => selectButton(b, b.dataset.sort === state.sort));
  if (!meta) return;
  const view = $('#view');
  if (loadError) { view.innerHTML = errorView(loadError); return; }
  const h = H.get(state.hero);
  if (state.pairs) return renderPairs(view, h);
  if (!h) {
    view.innerHTML = `<div class="ct-blank"><strong>选择英雄，查看克制关系</strong>
      点击左侧头像，或按 / 搜索中英文名，回车选择。<br>也可以从控制面板直接点击已选英雄的头像。</div>`;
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
    ${list.length > state.top ? `<button class="ct-more">显示全部对位（还有 ${list.length - state.top} 个）</button>` : ''}</div>`;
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
  if (e.target.closest('[data-retry]')) return meta ? show() : init();
  if (e.target.closest('.ct-more')) {
    const view = $('#view');
    const scroll = view.scrollTop;
    state.top = ALL;
    render();
    view.scrollTop = scroll;
    return;
  }
  const to = e.target.closest('.ct-go');
  if (to) { go(Number(to.dataset.id)); return; }
});

// ---------- 地址栏 ----------

function go(id, team = state.pairs) {
  location.hash = team ? `pairs${id ? `/${id}` : ''}` : String(id || '');
}

let request = 0;
async function show() {
  if (!meta) return;
  const current = ++request;
  loadError = '';
  const [first, second] = location.hash.slice(1).split('/');
  const team = first === 'pairs';
  const id = Number(team ? second : first);
  const hero = H.has(id) ? id : null;
  if (state.pairs !== team || state.hero !== hero) $('#partner').value = '';
  state.pairs = team;
  state.hero = hero;
  selectButton($('#vs'), !team);
  selectButton($('#pairs'), team);
  $('#pair-tools').hidden = !team;
  $('#pair-all').hidden = !state.hero;
  $('#partner').placeholder = state.hero ? '搜搭档（中文名 / 英文名）' : '按英雄名筛选组合';
  $('#only-why').closest('label').hidden = team;
  $('#min-label').textContent = team ? '同队局数' : '对位局数';
  $('#seg-min').hidden = team;
  $('#seg-pair-min').hidden = !team;
  $('#seg-top').closest('.field').hidden = team;
  $('#pair-pages').hidden = true;
  drawGrid();
  render();
  $('#grid .ct-hb.on')?.scrollIntoView({ block: 'nearest' });
  if (team ? pairs : !state.hero || cache.has(id)) return;
  try {
    const res = await getJSON(team ? '/api/counters/pairs' : `/api/counters/${id}`);
    if (!res.ok) throw new Error(res.message || '助手暂时无法提供数据');
    if (current !== request) return;
    if (team) pairs = res.pairs.filter((r) => H.has(r.a) && H.has(r.b));
    else cache.set(id, res.rows);
  } catch (e) {
    if (current !== request) return;
    loadError = e.message;
  }
  render();
}

window.addEventListener('hashchange', show);

async function init() {
  $('#view').innerHTML = '<div class="ct-blank">正在加载英雄数据…</div>';
  let res;
  try {
    res = await getJSON('/api/counters');
  } catch (e) {
    res = { ok: false, message: `连不上助手：${e.message}` };
  }
  if (!res.ok) {
    $('#view').innerHTML = errorView(res.message);
    showMessage(res.message, true);
    return;
  }
  meta = res;
  $('#search').disabled = false;
  meta.heroes.sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
  meta.heroes.forEach((h) => H.set(h.id, h));
  state.min = meta.min_pair;
  const d = new Date(meta.fetched_at * 1000);
  showMessage(`版本 ${meta.patch || '?'}${meta.kb_patch ? `（技能原文 ${meta.kb_patch}）` : '（还没有知识库，不显示机制理由）'} · ${meta.rank} · 天梯全英雄选择 · `
    + `${fmt(meta.matches)} 局（${meta.since ? '只算当前版本上线以后' : `最近 ${meta.days} 天`}，${d.getMonth() + 1} 月 ${d.getDate()} 日拉的）· 和选人推荐同一份数据`);
  show();
}
init();
