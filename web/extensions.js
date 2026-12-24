// 面板仅在用户打开扩展时检查安装状态。关闭对话框不打断下载。
const manager = window.extensionManager;
const dialog = document.querySelector('#extensions');
const list = document.querySelector('#extension-list');
const message = document.querySelector('#extension-message');
const windows = new Map();
const pending = new Map();

function report(text, error = false) {
  message.textContent = text;
  message.classList.toggle('error', error);
}

function element(parent, tag, className, text) {
  const node = document.createElement(tag);
  node.className = className;
  if (text) node.textContent = text;
  parent.append(node);
  return node;
}

function card(ext) {
  const section = element(list, 'section', 'dlg-sec');
  const heading = element(section, 'h3', '', ext.title);
  element(heading, 'span', `ext-state${ext.dir ? ' ready' : ''}`, !ext.dir ? '未安装' :
    ext.activeManaged ? '已安装' : '可使用 · 已有程序');
  element(section, 'p', 'dlg-sub', ext.description);
  const size = Math.ceil(ext.bytes / 1048576);
  element(section, 'div', 'ext-path', ext.dir ? `${ext.product} · ${ext.dir}` :
    ext.supported ? `${ext.product} ${ext.version} · 官方 GitHub 下载 · ${size} MiB` :
      '当前平台暂不支持自动安装，请选择已安装的程序目录。');
  const actions = element(section, 'div', 'ext-actions');
  function button(label, fn, style = '') {
    const b = element(actions, 'button', `btn ${style}`, label);
    b.type = 'button';
    b.onclick = fn;
  }
  const job = pending.get(ext.id);
  if (job) {
    if (job.action !== 'install') return element(actions, 'span', 'dlg-sub', '正在处理…');
    job.bar = element(actions, 'progress', '');
    job.bar.max = 100;
    job.label = element(actions, 'span', 'dlg-sub');
    progress(ext.id, job.percent);
    button('取消下载', () => manager.manage('cancel', ext.id));
    return;
  }
  if (ext.dir) {
    button(`打开${ext.title}`, () => {
      const win = windows.get(ext.id);
      if (win && !win.closed) win.focus();
      else windows.set(ext.id, window.open(ext.page, ext.id));
      dialog.close();
    }, 'btn-primary');
  } else if (ext.supported && !ext.managed) {
    button('下载并安装', () => change(ext.id, 'install'), 'btn-primary');
  }
  button(ext.dir ? '更换目录' : '选择已有程序', () => change(ext.id, 'locate'));
  if (ext.managed) button(`卸载 ${ext.version}`, () => change(ext.id, 'remove'), 'btn-ghost remove');
}

let request = 0;
async function refresh() {
  const current = ++request;
  try {
    const entries = await manager.list();
    if (current !== request) return;
    if (!Array.isArray(entries)) throw new Error(entries?.error || '无法读取扩展列表。');
    list.replaceChildren();
    entries.forEach(card);
  } catch (err) { report(err.message, true); }
}

function progress(id, percent) {
  const job = pending.get(id);
  if (!job) return;
  job.percent = percent;
  if (!job.bar) return;
  job.bar.value = percent;
  job.label.textContent = percent === 100 ? '校验并解压…' : `正在下载 ${percent}%`;
}
manager?.onProgress(progress);

async function change(id, action) {
  if (pending.has(id)) return;
  pending.set(id, { action, percent: 0 });
  report('');
  refresh();
  try {
    const result = await manager.manage(action, id);
    if (result?.error) throw new Error(result.error);
    if (result?.cancelled) report('下载已取消。');
    else if (action === 'install') report('安装完成，可以打开扩展了。');
  } catch (err) {
    report(err.message + (action === 'install' ? ' 可重试或选择已有程序。' : ''), true);
  } finally {
    pending.delete(id);
    refresh();
  }
}

export function openExtensions() {
  dialog.showModal();
  if (!manager) {
    report('请在助手桌面版中管理和使用扩展。');
    return;
  }
  if (!pending.size) report('');
  refresh();
}
