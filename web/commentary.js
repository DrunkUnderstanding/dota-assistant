import { getJSON } from './api.js';

const $ = selector => document.querySelector(selector);
const video = $('video');
const editor = window.filmcraft;
const manual = [];
const omitted = new Set();
let games = [], file, dir, busy = false;

function show(message, error = false) {
  $('#result').textContent = message;
  $('#result').classList.toggle('error', error);
}

function controls() {
  $('#create').disabled = !file || !dir || busy;
  $('#choose').disabled = $('#locate').disabled = busy;
  $('main').inert = busy;
}

function status(info) {
  if (!info) return;
  if (info.error) return show(info.error, true);
  dir = info.dir;
  $('#editor').textContent = dir ? 'FilmCraft 已就绪' : '请选择 FilmCraft 便携版目录';
  $('#editor').title = dir;
  $('#download').hidden = !!dir;
  controls();
}

if (editor) {
  editor.status().then(status);
  $('#locate').onclick = async () => status(await editor.locate());
  $('#download').onclick = () => editor.download();
  $('#reveal').onclick = () => editor.reveal();
} else {
  $('#editor').textContent = '请在助手桌面版中创建工程';
  $('#locate').hidden = true;
}

function format(seconds) {
  const n = Math.floor(Math.abs(seconds));
  return `${seconds < 0 ? '-' : ''}${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`;
}

function parse(input, signed = false) {
  const match = /^(-?)(\d{1,4}):([0-5]\d)$/.exec(input.value.trim());
  if (!match || (match[1] && !signed)) throw new Error('请填分:秒，例如 03:25。只有游戏时钟可以为负。');
  return (match[1] ? -1 : 1) * (Number(match[2]) * 60 + Number(match[3]));
}

function markers() {
  const game = games.find(g => g.id === $('#match').value);
  const list = [...manual];
  if (game) {
    const offset = parse($('#videoTime')) - parse($('#clock'), true);
    for (const event of game.events) {
      if (!omitted.has(event)) list.push({
        seconds: event.clock + offset, name: `${event.title} · 局内 ${format(event.clock)}`, event,
      });
    }
  }
  return list.sort((a, b) => a.seconds - b.seconds);
}

function inside(m) {
  return m.seconds >= 0 && (!Number.isFinite(video.duration) || m.seconds < video.duration);
}

function refresh() {
  const list = $('#markers');
  list.replaceChildren();
  $('#count').textContent = '';
  let all;
  try { all = markers(); }
  catch (e) { list.textContent = e.message; return; }
  const valid = all.filter(inside);
  const skipped = all.length - valid.length;
  $('#count').textContent = `${valid.length} 个` + (skipped ? ` · 已略过片外 ${skipped} 个` : '');
  if (!valid.length) list.textContent = skipped ? '请核对录像范围和两个时间。' : '可以直接建工程，也可先添加解说提示。';
  for (const m of valid) {
    const row = document.createElement('div');
    row.className = 'row';
    const seek = document.createElement('button');
    seek.textContent = format(m.seconds);
    seek.disabled = !Number.isFinite(video.duration);
    seek.onclick = () => { video.pause(); video.currentTime = m.seconds; };
    const text = document.createElement('span');
    text.textContent = m.name;
    const remove = document.createElement('button');
    remove.textContent = '移除';
    remove.onclick = () => {
      if (m.event) omitted.add(m.event);
      else manual.splice(manual.indexOf(m), 1);
      refresh();
    };
    row.append(seek, text, remove);
    list.append(row);
  }
}

$('#choose').onclick = () => $('#file').click();
$('#file').onchange = e => {
  const next = e.target.files[0];
  if (!next) return;
  e.target.value = '';
  if (file && (manual.length || $('#match').value) && !confirm('切换录像会清空当前标记和对齐设置，继续吗？')) return;
  manual.length = 0;
  $('#time').value = $('#videoTime').value = $('#clock').value = '00:00';
  $('#match').value = '';
  $('#match').onchange();
  file = next;
  $('#name').textContent = file.name;
  if (video.src) URL.revokeObjectURL(video.src);
  video.src = URL.createObjectURL(file);
  video.hidden = false;
  $('#hint').hidden = true;
  controls();
  refresh();
};
video.onloadedmetadata = refresh;
video.onerror = () => {
  video.hidden = true;
  $('#hint').hidden = false;
  $('#hint').textContent = '此编码无法在助手中预览。可手填时间并交给 FilmCraft 读取，片外标记会自动略过。';
  refresh();
};
$('#now').onclick = () => { $('#time').value = format(video.currentTime); };
$('#align').onclick = () => { $('#videoTime').value = format(video.currentTime); refresh(); };
$('#videoTime').oninput = $('#clock').oninput = refresh;
$('#match').onchange = () => {
  omitted.clear();
  $('#sync').hidden = !$('#match').value;
  refresh();
};
$('#note').onsubmit = e => {
  e.preventDefault();
  try {
    const m = { seconds: parse($('#time')), name: $('#text').value.trim() };
    if (!m.name || !inside(m)) throw new Error('请填写备注，并选择录像范围内的时间。');
    manual.push(m);
    $('#text').value = '';
    show('标记已添加，点列表中的时间可回看。');
    refresh();
  } catch (err) { show(err.message, true); }
};
$('#create').onclick = async () => {
  try {
    const list = markers().filter(inside).map(({ seconds, name }) => ({ seconds, name }));
    if (!list.length && $('#match').value && !confirm('没有可写入的对局标记，仍要创建空标记工程吗？')) return;
    video.pause();
    busy = true;
    controls();
    show('正在导入原片并建立时间轴…');
    const result = await editor.create(file, list);
    if (result.error) throw new Error(result.error);
    $('#reveal').hidden = false;
    show(`已创建工程，写入 ${result.count} 个标记${result.skipped ? `，略过片外 ${result.skipped} 个` : ''}。${result.project}`);
  } catch (err) { show(err.message, true); }
  finally { busy = false; controls(); }
};

refresh();
getJSON('/api/commentary').then(data => {
  games = data.matches || [];
  for (const game of games) {
    $('#match').add(new Option(`${game.date} · ${game.hero || '对局'} · ${game.id}`, game.id));
  }
  $('#records').textContent = data.message || (games.length
    ? '仅在有对应记录时选择。标记来自对线和死亡复盘。'
    : '本机暂无对局记录，可直接给录像添加标记。');
}).catch(() => { $('#records').textContent = '无法读取对局，仍可添加标记。'; });
