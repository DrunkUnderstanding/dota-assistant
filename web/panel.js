// 控制面板：把 Python 推来的快照画出来，把操作发回去。局面以 Python 那边为准，这里不存状态。
import { act, connect, getJSON } from './api.js';
import { openExtensions } from './extensions.js';
import { ATTRS, applyOverlayStyle, bindOverlayClicks, esc, portrait, renderOverlay, searchHeroes } from './view.js';

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const SIDES = ['radiant', 'dire'];
const SIDE_NAME = { radiant: '天辉', dire: '夜魇' };

let state = null;
let heroes = [];
let lastMessage = '';

const narrow = matchMedia('(max-width: 1060px)');
const drawer = matchMedia('(max-width: 650px)');
function setCompact(compact) {
  document.body.classList.toggle('compact', compact);
  $('#btn-sidebar').setAttribute('aria-expanded', String(!compact));
}
setCompact(narrow.matches);
narrow.addEventListener('change', () => setCompact(narrow.matches));
drawer.addEventListener('change', () => setCompact(narrow.matches));
$('#btn-sidebar').addEventListener('click', () => setCompact(!document.body.classList.contains('compact')));
document.addEventListener('click', (e) => {
  if (drawer.matches && !e.target.closest('#btn-sidebar')) setCompact(true);
});
document.addEventListener('keydown', (e) => {
  if (drawer.matches && e.key === 'Escape' && !$('dialog[open]')) setCompact(true);
});

// ---------- 格子 ----------

for (const side of SIDES) {
  const box = $(`.team[data-side="${side}"] .slots`);
  for (let i = 0; i < 5; i++) {
    box.insertAdjacentHTML('beforeend', `
      <div class="draft-slot" data-i="${i}">
        <button class="slot-art" type="button" title="按属性选择英雄"><span class="plus">+</span></button>
        <input type="text" aria-label="${SIDE_NAME[side]}第 ${i + 1} 格" autocomplete="off" spellcheck="false" placeholder="第 ${i + 1} 格">
        <button class="slot-change" type="button" aria-haspopup="dialog" aria-label="更换${SIDE_NAME[side]}第 ${i + 1} 格的英雄" title="按属性更换英雄">换人</button>
      </div>`);
    const slot = box.lastElementChild;
    const input = $('input', slot);
    const art = $('.slot-art', slot);
    art.addEventListener('click', () => {
      if (art.dataset.hero) openCounters(Number(art.dataset.hero));
      else openPicker(side, i);
    });
    $('.slot-change', slot).addEventListener('click', () => openPicker(side, i));
    input.dataset.side = side;
    input.dataset.index = i;
    attachAutocomplete(input, (text) => commitSlot(side, i, text));
  }
}

function commitSlot(side, i, text) {
  const cur = state?.slots[side][i].text ?? '';
  if (text.trim() === cur) return;
  run('set_slot', { side, index: i, text });
}

const bans = $('#bans');
attachAutocomplete(bans, (text) => {
  if (text !== (state?.bans_text ?? '')) run('set_bans', { text });
}, true);

function paintSlots(s) {
  // 不知道阵营时先按 side_assumed 分友敌，标签注明推测。
  const v = s.overlay.view;
  const mine = v?.side || v?.side_assumed;
  const q = v?.side ? '' : '？';
  for (const side of SIDES) {
    const team = $(`.team[data-side="${side}"]`);
    team.classList.toggle('is-mine', mine === side);
    $('.team-tag', team).textContent = mine ? (mine === side ? '我方' : '对方') + q : '';
    $('.team-tag', team).title = q ? '阵营未确认，暂按天辉计算。可在「我的阵营」手动切换' : '';
    $('.team-count', team).textContent = `${s.slots[side].filter((slot) => slot.hero_id).length} / 5`;
    $$('.draft-slot', team).forEach((el, i) => {
      const slot = s.slots[side][i];
      const input = $('input', el);
      if (document.activeElement !== input) input.value = input._sent = slot.text;   // 正在改的格子不覆盖
      input.placeholder = slot.guess ? `? ${slot.guess}` : `第 ${i + 1} 格`;
      input.setAttribute('aria-invalid', String(!slot.valid));
      el.classList.toggle('is-bad', !slot.valid);
      el.classList.toggle('has-hero', !!slot.hero_id);
      const art = $('.slot-art', el);
      const key = `${slot.hero_id || ''}|${slot.score ?? ''}|${slot.valid}|${slot.text}`;
      if (art.dataset.key === key) return;
      art.dataset.key = key;
      art.dataset.hero = slot.hero_id || '';
      art.setAttribute('aria-label', slot.hero_id ? `查看${slot.text}的克制关系` : `为${SIDE_NAME[side]}第 ${i + 1} 格选择英雄`);
      const score = slot.score != null ? `<span class="slot-score">${slot.score.toFixed(2)}</span>` : '';
      art.innerHTML = slot.hero_id
        ? `<img src="${portrait(slot.hero_id)}" alt="${esc(slot.text)}">${score}`
        : (slot.valid ? '<span class="plus">+</span>' : '<span>未找到</span>') + score;
      art.title = [slot.hero_id ? `${slot.text} · 查看克制和搭配` : '按属性选择英雄', slot.score != null ? `相似度 ${slot.score.toFixed(2)}` : '']
        .filter(Boolean).join('\n');
    });
  }
  if (document.activeElement !== bans) bans.value = bans._sent = s.bans_text;
  if (picker.open) syncPickerSlots();
}

// ---------- 设置 ----------

function bindSeg(id, key, cast = (v) => v) {
  $(`#${id}`).addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (b) run('set', { key, value: cast(b.dataset.v) });
  });
}
bindSeg('seg-position', 'position', Number);
bindSeg('seg-side', 'side_mode');
bindSeg('seg-mode', 'mode');
$('#opt-voice').addEventListener('change', (e) => run('set', { key: 'voice', value: e.target.checked }));
$('#opt-scan').addEventListener('change', (e) => run('set', { key: 'scan_without_gsi', value: e.target.checked }));
const TIMERS = ['buyback_timer', 'ult_timer', 'item_bar'];   // 叠加层卡片「顶栏计时」：买活 / 对面大招小条；「出装竖条」
for (const k of TIMERS) $(`#opt-${k}`).addEventListener('change', (e) => run('set', { key: k, value: e.target.checked }));

function paintSettings(st) {
  const mark = (id, v) => $$(`#${id} button`).forEach((b) => {
    const on = b.dataset.v === String(v);
    b.classList.toggle('on', on);
    b.setAttribute('aria-pressed', String(on));
  });
  mark('seg-position', st.position);
  mark('seg-side', st.side_mode);
  mark('seg-mode', st.mode);
  $('#opt-voice').checked = st.voice;
  $('#opt-scan').checked = st.scan_without_gsi;
  for (const k of TIMERS) $(`#opt-${k}`).checked = st[k];
}

// ---------- 设置窗口（账号、AI 来源、热键） ----------
// 密钥不从 Python 发过来，只知道设没设、末 4 位；框里留空 = 不改

const dlg = $('#settings');
const form = $('#settings-form');
const PROVIDER_HINT = {
  claude_code: '用这台电脑上的 Claude Code。Key 和地址都留空 = 用它自己登录的账号；用中转站（例如 DuckCoding 的 Claude Code 分组）就填中转站给的 Key 和地址。',
  anthropic: '自己的 Anthropic API Key（console.anthropic.com），按用量付费，地址留空；支持直接 API 调用的中转站也可以填它的地址。',
  openai: 'OpenAI 兼容接口：DeepSeek、通义千问、Kimi 等。填那家的接口地址、Key 和模型名。不是 Claude，打法质量没验证过。',
};
const DEFAULT_MODEL = { claude_code: 'claude-opus-5-5', anthropic: 'claude-opus-5-5', openai: '' };

function secretPlaceholder(m, empty) {
  return m.set ? `已设置${m.tail ? `（…${m.tail}）` : ''}，留空不改` : empty;
}

const URL_PLACEHOLDER = {
  claude_code: '留空；中转站填它给的地址，例如 https://api.duckcoding.ai',
  anthropic: '留空 = Anthropic 官方',
  openai: '例如 https://api.deepseek.com/v1',
};

function showProvider() {
  const p = form.ai_provider.value;
  form.ai_base_url.placeholder = URL_PLACEHOLDER[p] || '';
  if (!form.dataset.keySet) form.ai_api_key.placeholder = p === 'claude_code' ? '留空 = 用 Claude Code 自己的登录' : '必填';
  $$('[data-for]', form).forEach((el) => { el.hidden = !el.dataset.for.split(' ').includes(p); });
  $('#provider-hint').textContent = PROVIDER_HINT[p] || '';
}

function openSettings() {
  const c = state?.config;
  if (!c) return;
  $('#settings-error').textContent = '';
  form.account_id.value = c.account_id || '';
  form.duo_account_id.value = c.duo_account_id || '';
  form.stratz_token.value = '';
  form.stratz_token.placeholder = secretPlaceholder(c.stratz_token, '没有可以不填');
  form.ai_plan.checked = c.ai_plan;
  form.ai_provider.innerHTML = Object.entries(c.providers).map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('');
  form.ai_provider.value = c.ai_provider;
  form.ai_api_key.value = '';
  form.ai_api_key.placeholder = secretPlaceholder(c.ai_api_key, '必填');
  form.dataset.keySet = c.ai_api_key.set ? '1' : '';
  form.ai_base_url.value = c.ai_base_url;
  form.ai_model.value = c.ai_model;
  form.dota_dir.value = c.dota_dir;
  form.dota_dir.placeholder = c.dota_found ? `留空 = 自动找（现在用的：${c.dota_found}）` : '没自动找到，填 dota 2 beta 那个文件夹';
  form.uncensor.checked = c.uncensor;
  $('#uncensor-note').textContent = c.uncensor_note ? `最近一次：${c.uncensor_note}` : '';
  $('#uncensor-note').hidden = !c.uncensor_note;
  form.dataset.provider = c.ai_provider;
  showProvider();
  paintHotkeyForm(c.hotkeys);
  dlg.showModal();
}

// 热键：只给 F1~F12 选。单个字母虽然能注册，但会把 Dota 里这个键整个吃掉
const KEY_CHOICES = Array.from({ length: 12 }, (_, i) => `F${i + 1}`);

function paintHotkeyForm(list) {
  $('#hotkeys').innerHTML = list.map((h) => {
    const opts = KEY_CHOICES.includes(h.key) ? KEY_CHOICES : [h.key, ...KEY_CHOICES];   // config 里手写了别的键也留着
    return `<label class="row"><span>${esc(h.text)}</span>
      <select data-hotkey="${esc(h.field)}">${opts.map((k) => `<option${k === h.key ? ' selected' : ''}>${esc(k)}</option>`).join('')}</select>
    </label>`;
  }).join('');
  markDupKeys();
}

function markDupKeys() {
  const sels = $$('#hotkeys select');
  const count = {};
  sels.forEach((x) => { count[x.value] = (count[x.value] || 0) + 1; });
  sels.forEach((x) => x.classList.toggle('is-dup', count[x.value] > 1));
  return sels.some((x) => count[x.value] > 1);
}

$('#hotkeys').addEventListener('change', markDupKeys);

form.ai_provider.addEventListener('change', () => {
  // 换来源时，模型名还是上一家的默认值就跟着换（换到 OpenAI 兼容接口要自己填）
  const prev = form.dataset.provider;
  const next = form.ai_provider.value;
  if (!form.ai_model.value.trim() || form.ai_model.value === DEFAULT_MODEL[prev]) form.ai_model.value = DEFAULT_MODEL[next];
  form.dataset.provider = next;
  showProvider();
});

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const payload = {
    account_id: form.account_id.value.trim(),
    duo_account_id: form.duo_account_id.value.trim(),
    ai_plan: form.ai_plan.checked,
    ai_provider: form.ai_provider.value,
    ai_model: form.ai_model.value.trim(),
    ai_base_url: form.ai_base_url.value.trim(),
    dota_dir: form.dota_dir.value.trim(),
    uncensor: form.uncensor.checked,
  };
  // 有输入才发：只输了空白 = 清掉，什么都没输 = 不改
  if (form.stratz_token.value) payload.stratz_token = form.stratz_token.value.trim();
  if (form.ai_api_key.value) payload.ai_api_key = form.ai_api_key.value.trim();
  if (markDupKeys()) {
    $('#settings-error').textContent = '热键重复，请换一个再保存';
    $('select.is-dup', form).focus();
    return;
  }
  payload.hotkeys = Object.fromEntries($$('#hotkeys select').map((x) => [x.dataset.hotkey, x.value]));
  const res = await act('save_settings', payload);
  if (!res.ok) { $('#settings-error').textContent = res.message; return; }
  showMessage(res.message);
  dlg.close();
});

$('#settings-cancel').addEventListener('click', () => dlg.close());
$('#btn-settings').addEventListener('click', openSettings);
// 工具页在独立窗口中打开，已经打开的直接切过去。
$('#btn-extensions').addEventListener('click', openExtensions);

let matesWin = null;
$('#btn-mates').addEventListener('click', () => {
  if (matesWin && !matesWin.closed) matesWin.focus();
  else matesWin = window.open('/mates.html', 'mates');
});
// 克制和搭配共用窗口。切页签保留选中的英雄，点格子头像直接看该英雄。
let countersWin = null;
function openCounters(heroId, pairs = false) {
  const opened = countersWin && !countersWin.closed;
  const id = heroId || (opened && countersWin.location.hash.match(/\d+$/)?.[0]) || '';
  const hash = pairs ? `#pairs${id ? `/${id}` : ''}` : id ? `#${id}` : '';
  if (opened) {
    countersWin.location.hash = hash;
    countersWin.focus();
  } else countersWin = window.open(`/counters.html${hash}`, 'counters');
}
$('#btn-counters').addEventListener('click', () => openCounters());
$('#btn-pairs').addEventListener('click', () => openCounters(null, true));
// 点状态或底栏快捷键直接跳到对应设置。
$('#status').addEventListener('click', (e) => {
  if (e.target.closest('.chip-dota')) {         // 没找到 Dota 目录：点状态直接去填
    openSettings();
    $('#dota-head').scrollIntoView({ block: 'start' });
    form.dota_dir.focus();
    return;
  }
});
$('#shortcuts').addEventListener('click', (e) => {
  if (!e.target.closest('.chip-key')) return;
  openSettings();
  $('#hotkeys-head').scrollIntoView({ block: 'start' });
});

// 第一次打开、什么都没填时主动弹一次（只弹一次，之后点侧栏「设置」）
let firstRunChecked = false;
function maybeFirstRun(c) {
  if (firstRunChecked || !c) return;
  firstRunChecked = true;
  let seen = false;
  try { seen = localStorage.getItem('settings_seen') === '1'; localStorage.setItem('settings_seen', '1'); } catch { /* 存不了就每次都看情况 */ }
  if (!seen && !c.account_id && !c.stratz_token.set) openSettings();
}

// ---------- 状态 / 按钮 ----------

$$('[data-act]').forEach((b) => b.addEventListener('click', () => run(b.dataset.act)));

function paintStatus(s) {
  const st = s.status;
  const gsiDot = { ok: 'dot-ok', off: '', disabled: '', busy: 'dot-bad', nodota: 'dot-bad' }[st.gsi.state];
  const keys = st.hotkeys.map((h) => {
    const failed = st.hotkeys_failed.includes(h.key);
    const tip = `${h.key} ${h.text}${failed ? '（注册失败，被别的程序占用）' : ''}，点这里改键`;
    return `<button class="chip chip-key ${failed ? 'chip-fail' : ''}" title="${esc(tip)}"><kbd>${esc(h.key)}</kbd>${esc(h.short || h.text)}</button>`;
  }).join('');
  const tag = st.gsi.state === 'nodota' ? 'button' : 'span';
  const status = `<${tag} class="chip ${tag === 'button' ? 'chip-dota' : ''}" title="${esc(st.gsi.tip)}"><i class="dot ${gsiDot}"></i>${esc(st.gsi.text)}</${tag}>
    <span class="chip"><i class="dot ${st.calibrated ? 'dot-ok' : 'dot-warn'}"></i>${st.calibrated ? '已校准' : '未校准'}</span>`;
  for (const [el, html] of [[$('#status'), status], [$('#shortcuts'), keys]]) {
    if (el._html !== html) el.innerHTML = el._html = html;
  }
  $('#last-scan').textContent = st.last_scan ? `上次识别 ${st.last_scan}` : '尚未识别';
  $('#btn-toggle').textContent = s.overlay.visible ? '隐藏叠加层' : '显示叠加层';
  $('#btn-toggle').setAttribute('aria-pressed', String(s.overlay.visible));
  if (st.message && st.message !== lastMessage) showMessage(st.message);
  lastMessage = st.message;
}

function showMessage(text, error = false) {
  const f = $('#footer');
  f.textContent = text;
  f.title = text;
  f.classList.toggle('is-error', error);
}

async function run(type, payload) {
  const res = await act(type, payload);
  if (!res.ok) showMessage(res.message, true);
  else if (type === 'refresh') showMessage('已按当前阵容重新推荐');
  else if (res.message) showMessage(res.message);
}

// ---------- 按属性选英雄。直接输入和点头像都通过 commitSlot 更新同一格 ----------
const picker = $('#hero-picker');
const pickerSearch = $('#picker-search');
const pickerAttrs = $('#picker-attrs');
const pickerGrid = $('#picker-grid');
let pickerSlot;
let pickerAttr = '';

pickerAttrs.innerHTML = [['', '全部'], ...ATTRS].map(([key, label]) =>
  `<button data-attr="${key}">${label}</button>`).join('');

function openPicker(side, index) {
  pickerSlot = { side, index };
  pickerAttr = '';
  pickerSearch.value = '';
  $('#picker-title').textContent = `${SIDE_NAME[side]}第 ${index + 1} 格 · 选择英雄`;
  drawPicker();
  picker.showModal();
}

function drawPicker() {
  for (const b of pickerAttrs.children) {
    const active = b.dataset.attr === pickerAttr;
    b.classList.toggle('on', active);
    b.setAttribute('aria-pressed', String(active));
  }
  const matches = searchHeroes(heroes, pickerSearch.value).filter((h) => !pickerAttr || h.attr === pickerAttr);
  if (!pickerSearch.value.trim()) matches.sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
  const empty = heroes.length ? '没有匹配的英雄，试试切换属性或修改搜索词' :
    heroCount ? '正在加载英雄…' : '暂无英雄列表，可关闭后直接输入英雄名';
  pickerGrid.innerHTML = matches.map((h) => `
    <button data-id="${h.id}" title="${esc(h.name)}（${esc(h.en)}）">
      <img src="${portrait(h.id)}" alt="" loading="lazy"><span>${esc(h.name)}</span>
    </button>`).join('') || `<p role="status">${empty}</p>`;
  pickerGrid.scrollTop = 0;
  syncPickerSlots();
}

// 识别结果随时可能更新，只改占用标记，保留筛选、滚动位置和鼠标下的英雄。
function syncPickerSlots() {
  if (!state) return;
  const { side, index } = pickerSlot;
  const current = state.slots[side][index];
  $('#picker-clear').hidden = !current.text;
  const taken = new Set(SIDES.flatMap((s) => state.slots[s].filter((slot) => slot !== current).map((slot) => slot.hero_id)));
  for (const b of $$('button', pickerGrid)) {
    const id = Number(b.dataset.id);
    b.disabled = taken.has(id);
    b.classList.toggle('current', id === current.hero_id);
  }
}

function chooseHero(text) {
  const { side, index } = pickerSlot;
  picker.close();
  commitSlot(side, index, text);
}

pickerAttrs.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  pickerAttr = b.dataset.attr;
  drawPicker();
  pickerSearch.focus();
});
pickerSearch.addEventListener('input', drawPicker);
pickerSearch.addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode === 229 || e.key !== 'Enter' || !pickerSearch.value.trim()) return;
  e.preventDefault();
  $('button', pickerGrid)?.click();
});
pickerGrid.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (b && !b.disabled) chooseHero($('span', b).textContent);
});
$('#picker-clear').addEventListener('click', () => chooseHero(''));
$('#picker-close').addEventListener('click', () => picker.close());

// ---------- 英雄名自动补全 ----------

const ac = $('#ac');
let acState = null;   // { input, items, on, onCommit, multi }

function tokenOf(input, multi) {
  if (!multi) return input.value.trim();
  const parts = input.value.split(/[,，]/);
  return parts[parts.length - 1].trim();
}

function match(q) {
  return q ? searchHeroes(heroes, q).slice(0, 8) : [];
}

function openAc(input, onCommit, multi) {
  const items = match(tokenOf(input, multi));
  if (!items.length) return closeAc();
  acState = { input, items, on: 0, onCommit, multi };
  ac.innerHTML = items.map((h, k) => `
    <div class="ac-item ${k === 0 ? 'on' : ''}" data-k="${k}"><img src="${portrait(h.id)}" alt="">${esc(h.name)}<small>${esc(h.en)}</small></div>`).join('');
  positionAc();
  ac.scrollTop = 0;
}

function positionAc() {
  if (!acState) return;
  const { input, items } = acState;
  const r = input.getBoundingClientRect();
  const bounds = $('#board').getBoundingClientRect();
  if (r.bottom < Math.max(0, bounds.top) || r.top > Math.min(innerHeight, bounds.bottom)) return closeAc();
  const width = Math.min(285, innerWidth - 16);
  const below = innerHeight - r.bottom - 12;
  const above = r.top - 12;
  const up = below < Math.min(284, items.length * 34 + 12) && above > below;
  ac.style.width = `${width}px`;
  ac.style.left = `${Math.max(8, Math.min(r.left, innerWidth - width - 8))}px`;
  ac.style.maxHeight = `${Math.min(284, up ? above : below)}px`;
  ac.style.top = up ? 'auto' : `${r.bottom + 4}px`;
  ac.style.bottom = up ? `${innerHeight - r.top + 4}px` : 'auto';
  ac.hidden = false;
}
for (const el of [$('#board'), $('.main')]) el.addEventListener('scroll', positionAc);
window.addEventListener('resize', positionAc);

function closeAc() {
  acState = null;
  ac.hidden = true;
}

function pick(k) {
  const { input, items, onCommit, multi } = acState;
  const name = items[k].name;
  if (multi) {
    const parts = input.value.split(/[,，]/).map((p) => p.trim());
    parts[parts.length - 1] = name;
    input.value = parts.filter(Boolean).join('，') + '，';
  } else {
    input.value = name;
  }
  closeAc();
  onCommit(multi ? input.value.replace(/[，,]\s*$/, '') : input.value);
  if (!multi) focusNext(input);
}

function focusNext(input) {
  const all = $$('.draft-slot input');
  const k = all.indexOf(input);
  if (k >= 0 && k + 1 < all.length) all[k + 1].focus();
  else input.blur();
}

function attachAutocomplete(input, commit, multi = false) {
  // 选补全项、回车、失焦都会提交，同一个值只发一次（paint 写回服务器的值时也会更新 _sent）
  const onCommit = (text) => {
    if (multi) text = text.replace(/[，,]\s*$/, '');
    if (text === input._sent) return;
    input._sent = text;
    commit(text);
  };
  input.addEventListener('input', () => openAc(input, onCommit, multi));
  input.addEventListener('keydown', (e) => {
    // 输入法确认候选字时也会收到回车，等组字完成后再处理选英雄和跳格。
    if (e.isComposing || e.keyCode === 229) return;
    if (acState?.input === input) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const n = acState.items.length;
        acState.on = (acState.on + (e.key === 'ArrowDown' ? 1 : n - 1)) % n;
        $$('.ac-item', ac).forEach((el, k) => el.classList.toggle('on', k === acState.on));
        $('.ac-item.on', ac).scrollIntoView({ block: 'nearest' });
        return;
      }
      if (e.key === 'Enter' || (e.key === 'Tab' && !e.shiftKey)) {
        if (tokenOf(input, multi)) { e.preventDefault(); pick(acState.on); return; }
      }
      if (e.key === 'Escape') { closeAc(); return; }
    }
    if (e.key === 'Enter') { onCommit(input.value); if (!multi) focusNext(input); }
  });
  input.addEventListener('blur', () => {
    // 补全项在 mousedown 时已经选定。失焦立即提交，避免先刷新或被新快照覆盖。
    if (acState?.input === input) closeAc();
    onCommit(input.value);
  });
}

ac.addEventListener('mousedown', (e) => {
  const item = e.target.closest('.ac-item');
  if (item && acState) { e.preventDefault(); pick(Number(item.dataset.k)); }
});

// ---------- 快捷操作：沿用页面按钮及查询窗口，Ctrl+K 只在面板有焦点时生效 ----------
const commands = $('#commands');
const commandSearch = $('#command-search');
const commandList = $('#command-list');
let choices = [];
let selected = 0;
function paintCommands() {
  const q = commandSearch.value.trim();
  const buttons = $$('.sidebar .btn-mates, .sidebar [data-act], .actions button, #btn-toggle, #btn-settings, #btn-extensions');
  choices = buttons.map((button) => ({
    name: button.textContent.trim(), hint: button.id === 'btn-extensions' ? '录像解说 · FilmCraft' :
      button.classList.contains('btn-mates') ? '打开窗口' : '操作',
    choose: () => button.click(),
  }));
  choices.push({
    name: '叠加层设置', hint: '外观、计时与出装',
    choose: () => {
      $('#overlay-options').open = true;
      $('#overlay-options summary').focus();
    },
  });
  choices = choices.filter((c) => c.name && (c.name + c.hint).includes(q));
  for (const h of match(q)) {
    choices.push({ name: h.name, hero: h.id, hint: '查看克制', choose: () => openCounters(h.id) });
  }
  selected = 0;
  commandList.innerHTML = choices.map((c, i) => `<button type="button" data-choice="${i}" class="${i ? '' : 'on'}">
    ${c.hero ? `<img src="${portrait(c.hero)}" alt="">` : ''}${esc(c.name)}<small>${esc(c.hint)}</small></button>`).join('')
    || '<p>没有匹配的操作或英雄</p>';
  commandList.scrollTop = 0;
}
function openCommands() {
  if ($('dialog[open]')) return;
  commandSearch.value = '';
  paintCommands();
  commands.showModal();
}
function chooseCommand(i) {
  if (!choices[i]) return;
  commands.close();
  choices[i].choose();
}
$('#btn-commands').addEventListener('click', openCommands);
document.addEventListener('keydown', (e) => {
  if (e.isComposing || !(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'k') return;
  e.preventDefault();
  if (!e.repeat) commands.open ? commands.close() : openCommands();
});
commandSearch.addEventListener('input', paintCommands);
commandSearch.addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode === 229 || !choices.length) return;
  if (e.key === 'Enter') {
    e.preventDefault(); // 不能让同一次回车再按下新弹窗里自动聚焦的按钮
    return chooseCommand(selected);
  }
  if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
  e.preventDefault();
  selected = (selected + (e.key === 'ArrowDown' ? 1 : -1) + choices.length) % choices.length;
  $$('button', commandList).forEach((b, i) => b.classList.toggle('on', i === selected));
  commandList.children[selected].scrollIntoView({ block: 'nearest' });
});
commandList.addEventListener('click', (e) => {
  const button = e.target.closest('button');
  if (button) chooseCommand(Number(button.dataset.choice));
});

// 右侧预览和叠加层一样能点：推荐英雄 → 选它怎么打，标签 → 翻页，× → 关卡片
bindOverlayClicks($('#preview'), run);
const stage = $('.preview-stage');
const jump = $('#btn-picks');
function syncJump() {
  const group = $('.ov-group', stage);
  jump.hidden = !group || stage.scrollHeight <= stage.clientHeight;
  if (jump.hidden) return;
  const atPicks = stage.scrollTop > 0 && (group.getBoundingClientRect().top <= stage.getBoundingClientRect().top + 16
    || stage.scrollTop + stage.clientHeight >= stage.scrollHeight - 1);
  jump.textContent = atPicks ? '回到顶部 ↑' : '跳到推荐 ↓';
}
stage.addEventListener('scroll', syncJump);
const previewSize = new ResizeObserver(syncJump);
previewSize.observe(stage);
previewSize.observe($('#preview'));
jump.addEventListener('click', () => {
  const group = $('.ov-group', stage);
  if (jump.textContent.includes('↑')) stage.scrollTop = 0;
  else if (group) stage.scrollTop += group.getBoundingClientRect().top - stage.getBoundingClientRect().top - 10;
});

// ---------- 叠加层外观：拖的时候只改内存（游戏里的叠加层马上跟着变），松手 / 点色块才写 config.toml ----------

const OV_COLORS = [
  ['#0a0d12', '默认（深蓝黑）'], ['#000000', '纯黑'], ['#1d2025', '深灰'],
  ['#0b1a2e', '深蓝'], ['#0d1f16', '深绿'], ['#22100e', '深红'], ['#1a1226', '深紫'],
];
$('#ov-swatches').innerHTML = OV_COLORS.map(([c, name]) =>
  `<button type="button" class="swatch" data-c="${c}" style="--c:${c}" title="${name}"></button>`).join('');

// 每个设置项只留最新的一次，前一次没回来就不发，免得拖滑块时把工作线程塞满
const styleQueue = new Map();
let styleBusy = false;
async function setStyle(key, value, save) {
  styleQueue.set(key, { value, save: save || styleQueue.get(key)?.save });
  if (styleBusy) return;
  styleBusy = true;
  while (styleQueue.size) {
    const [k, v] = styleQueue.entries().next().value;
    styleQueue.delete(k);
    const res = await act('set', { key: k, value: v.value, save: !!v.save });
    if (!res.ok) showMessage(res.message, true);
    else if (v.save) showMessage(res.message);
  }
  styleBusy = false;
}

const opacityInput = $('#ov-opacity');
const colorInput = $('#ov-color');
const showOpacity = (v) => { $('#ov-opacity-val').textContent = `${Math.round(v * 100)}%`; };
opacityInput.addEventListener('input', () => { showOpacity(opacityInput.value); setStyle('overlay_opacity', Number(opacityInput.value), false); });
opacityInput.addEventListener('change', () => setStyle('overlay_opacity', Number(opacityInput.value), true));
colorInput.addEventListener('input', () => setStyle('overlay_color', colorInput.value, false));
colorInput.addEventListener('change', () => setStyle('overlay_color', colorInput.value, true));
$('#ov-swatches').addEventListener('click', (e) => {
  const b = e.target.closest('.swatch');
  if (b) setStyle('overlay_color', b.dataset.c, true);
});

function paintOverlayStyle(style) {
  if (!style) return;
  applyOverlayStyle($('#preview'), style);
  if (document.activeElement !== opacityInput) { opacityInput.value = style.opacity; showOpacity(style.opacity); }
  if (document.activeElement !== colorInput) colorInput.value = style.color;
  $$('#ov-swatches .swatch').forEach((b) => b.classList.toggle('on', b.dataset.c === style.color));
  $('.swatch-custom').classList.toggle('on', !OV_COLORS.some(([c]) => c === style.color));
}

// ---------- 更新助手（检查 / 下载在 Python 后台跑，这里只画状态；app/upgrade.py） ----------

const upDlg = $('#upgrade');
const UP_BUSY = { checking: '正在检查…', downloading: '正在下载', installing: '正在安装…', restarting: '马上重启…' };
let closing = false;
let upLast = {};          // 最近一次的更新状态（关窗口时看要不要记「以后再说」）
let upDismissed = '';     // 这个版本刚说过以后再说：Python 那边记下之前别又弹出来

function upgradeLine(u) {
  if (!u || u.state === 'idle') return '还没检查过';
  const ver = u.current ? `当前 ${u.current}${u.latest ? `，GitHub 上最新 ${u.latest}` : ''}` : '';
  const what = u.state === 'error' ? u.error
    : UP_BUSY[u.state] ? UP_BUSY[u.state] + (u.state === 'downloading' ? ` ${Math.round(u.progress * 100)}%` : '')
    : u.available ? '有新版本，点侧栏「有新版本」看更新内容' : u.reason;
  return [ver, what].filter(Boolean).join('\n');
}

function paintUpgrade(u) {
  u = u || { state: 'idle' };
  const btn = $('#btn-upgrade');
  btn.hidden = !(u.available || u.state === 'restarting');
  $('#btn-upgrade-text').textContent = u.state === 'downloading' ? `下载中 ${Math.round(u.progress * 100)}%`
    : u.state === 'installing' ? '安装中…' : u.state === 'restarting' ? '正在重启…' : '有新版本';
  const line = $('#version-line');
  line.textContent = upgradeLine(u);
  line.classList.toggle('is-error', u.state === 'error');
  $('#btn-upgrade-check').disabled = ['checking', 'downloading', 'installing', 'restarting'].includes(u.state);
  $('#version-sub').textContent = { package: '免安装版：从 GitHub Release 下载新版本，替换后自动重启',
    git: '源码版：git pull 拉 GitHub 上的新提交，然后自动重启' }[u.mode] || '每次启动会在后台看一眼 GitHub，有新版本会弹窗告诉你';

  $('#upgrade-ver').textContent = u.current ? `${u.current} → ${u.latest}${u.size_mb ? `（下载 ${u.size_mb} MB）` : ''}` : '';
  // Release 说明是 Markdown：粗体 / 行内代码的记号去掉再显示（纯文本，不当 HTML）
  const notes = (u.notes || '').replace(/\*\*(.+?)\*\*/g, '$1').replace(/`([^`\n]+)`/g, '$1');
  $('#upgrade-notes').textContent = notes || '（这一版没写更新内容）';
  const busy = ['downloading', 'installing', 'restarting'].includes(u.state);
  const bar = $('#upgrade-progress');
  bar.hidden = u.state !== 'downloading';
  $('i', bar).style.width = `${Math.round((u.progress || 0) * 100)}%`;
  const status = $('#upgrade-status');
  status.textContent = u.state === 'error' ? `${u.error}${u.mode === 'package' ? `。下载太慢可以到 ${u.page} 手动下载 zip，解压覆盖` : ''}`
    : busy ? upgradeLine(u).split('\n').pop() : '';
  status.classList.toggle('is-error', u.state === 'error');
  $('#upgrade-go').disabled = busy || !u.available;
  $('#upgrade-go').textContent = u.state === 'error' ? '再试一次' : '更新并重启';
  $('#upgrade-later').disabled = u.state === 'restarting';
  upLast = u;
  remindUpgrade();
  // 新版本准备好了：关掉控制面板，Electron 退出、助手退出，收尾窗口接手（Python 那边几秒后也会强制关）
  if (u.state === 'restarting' && !closing) {
    closing = true;
    setTimeout(() => window.close(), 1500);
  }
}

// 查到新版本自己弹出来（Python 那边已经排除了「以后再说」过的版本和在一局里的时候）；
// 自动检查的等别的窗口（比如第一次启动的设置）关了再弹，手动「检查更新」的直接盖在设置上
function remindUpgrade() {
  const u = upLast;
  const otherOpen = $$('dialog[open]').some((d) => d !== upDlg);
  if (u.remind && !upDlg.open && u.latest !== upDismissed && (u.asked || !otherOpen)) upDlg.showModal();
}
// 别的窗口关了马上看一眼（状态没变时 Python 不推新快照）
$$('dialog').forEach((d) => { if (d !== upDlg) d.addEventListener('close', remindUpgrade); });

$('#btn-upgrade').addEventListener('click', () => { if (!upDlg.open) upDlg.showModal(); });
$('#upgrade-later').addEventListener('click', () => upDlg.close());
// 关闭后这个版本不再自动弹出，侧栏「有新版本」按钮还在。
upDlg.addEventListener('close', () => {
  if (!upLast.available || ['downloading', 'installing', 'restarting'].includes(upLast.state)) return;
  upDismissed = upLast.latest;
  act('upgrade_later');
});
$('#upgrade-go').addEventListener('click', async () => {
  $('#upgrade-go').disabled = true;
  const res = await act('upgrade_install');
  if (!res.ok) showMessage(res.message, true);
});
$('#btn-upgrade-check').addEventListener('click', async () => {
  $('#btn-upgrade-check').disabled = true;
  upDismissed = '';
  const res = await act('upgrade_check');
  if (!res.ok) showMessage(res.message, true);
});

// ---------- 启动 ----------

let heroCount = null;

connect((s) => {
  state = s;
  if (heroCount !== s.status.hero_count) {
    const count = heroCount = s.status.hero_count;
    getJSON('/api/heroes').then((h) => {
      if (count !== heroCount) return;
      heroes = h;
      if (picker.open) drawPicker();
    })
      .catch(() => {
        if (count !== heroCount) return;
        heroCount = null;
        if (picker.open) drawPicker();
        showMessage('英雄列表加载失败，可直接输入完整英雄名', true);
      });
  }
  maybeFirstRun(s.config);
  paintSettings(s.settings);
  paintSlots(s);
  paintStatus(s);
  if ($('#preview')._view?.kind !== s.overlay.view?.kind) stage.scrollTop = 0;
  if (renderOverlay($('#preview'), s.overlay.view)) syncJump();
  paintOverlayStyle(s.overlay.style);
  paintUpgrade(s.upgrade);
}, (ok) => {
  if (!ok) showMessage('和助手断开了（python 那边退出了？），正在重连…', true);
  else showMessage('已连接助手');
});
