// 本机 FilmCraft 适配。通过 CLI 写独立工程，不开启远程控制端口。
const fs = require('node:fs/promises');
const path = require('node:path');
const { spawn } = require('node:child_process');

const GUI = 'filmcraft.exe';
const CLI = 'filmcraft-cli.exe';
const TICKS = 254016000000;

async function available(dir) {
  if (!dir || !path.isAbsolute(dir)) return false;
  try {
    for (const name of [GUI, CLI]) {
      if (!(await fs.stat(path.join(dir, name))).isFile()) return false;
    }
    return true;
  } catch { return false; }
}

async function find(pref, managed) {
  const saved = await fs.readFile(pref, 'utf8').catch(() => '');
  if (await available(saved)) return saved;
  if (await available(managed)) return managed;
  for (const base of [process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, 'Programs'),
                      process.env.ProgramFiles]) {
    if (!base) continue;
    const root = path.join(base, 'FilmCraft');
    if (await available(root)) return root;
    const dirs = await fs.readdir(root).catch(() => []);
    for (const name of dirs.sort((a, b) => b.localeCompare(a, 'en', { numeric: true }))) {
      if (/^filmcraft-[\d.]+-windows-(x64|arm64)-portable$/i.test(name)
          && await available(path.join(root, name))) return path.join(root, name);
    }
  }
  return '';
}

function commands(dir, args, steps) {
  return new Promise((resolve, reject) => {
    const child = spawn(path.join(dir, CLI), ['--compact', ...args, 'run', '-'],
      { windowsHide: true, timeout: 120000, cwd: dir });
    let out = '', err = '';
    child.stdout.setEncoding('utf8').on('data', s => { out += s; });
    child.stderr.setEncoding('utf8').on('data', s => { err = (err + s).slice(-500); });
    child.once('error', reject);
    child.stdin.on('error', reject);
    child.once('close', code => {
      try {
        if (child.killed) throw new Error('读取录像超时，请检查文件或先截取短片。');
        if (code !== 0) throw new Error(err || 'FilmCraft 执行失败，请检查版本和录像格式。');
        const rows = out.trim().split(/\r?\n/).map(line => JSON.parse(line));
        if (rows.length !== steps.length || rows.some(r => !r.ok)) throw new Error('FilmCraft 未完成全部操作。');
        resolve(rows.map(r => r.result));
      } catch (e) { reject(e); }
    });
    child.stdin.end(steps.map(([id, params]) => JSON.stringify({ id, params })).join('\n') + '\n');
  });
}

async function createProject(dir, root, source, markers) {
  if (typeof source !== 'string' || !path.isAbsolute(source) || !/\.(mp4|m4v|mov|avi|webm|mkv)$/i.test(source)
      || !(await fs.stat(source)).isFile()) throw new Error('请重新选择本机录像。');
  if (!Array.isArray(markers) || markers.length > 500 || markers.some(m =>
    !Number.isFinite(m?.seconds) || m.seconds < 0 || m.seconds > 86400 ||
    typeof m.name !== 'string' || !m.name.trim() || m.name.length > 160)) {
    throw new Error('标记无效，最多可添加 500 个标记。');
  }
  await fs.mkdir(root, { recursive: true });
  const folder = await fs.mkdtemp(path.join(root, `${path.parse(source).name.slice(0, 48)}-`));
  const project = path.join(folder, 'Dota 解说.fcproj');
  const [imported] = await commands(dir, ['--save-as', project], [['file.import', { paths: [source] }]]);
  const item = imported.items?.[0];
  if (!item || imported.errors?.length) throw new Error('FilmCraft 无法导入录像，请检查编码或换用 MP4。');
  const [, , , sequence] = await commands(dir, ['--project', project, '--save'], [
    ['file.newSequence', { name: 'Dota 解说', fromItem: item }],
    ['timeline.setTrack', { track: 'A1', volumeDb: -12 }],
    ['timeline.setTrack', { track: 'A2', name: '我的解说' }],
    ['sequence.inspect', {}],
  ]);
  if (!(sequence.duration > 0 && sequence.video[0]?.items.length)) throw new Error('FilmCraft 未读到视频画面。');
  const valid = markers.filter(m => m.seconds * TICKS < sequence.duration);
  if (valid.length) {
    await commands(dir, ['--project', project, '--save'], valid.map(({ name, seconds }) =>
      ['markers.add', { target: 'program', name, seconds }]));
  }
  return { project, count: valid.length, skipped: markers.length - valid.length };
}

async function locate(win, pref) {
  const { dialog } = require('electron');
  const { filePaths } = await dialog.showOpenDialog(win, {
    title: '选择官方 FilmCraft 文件夹（含 filmcraft.exe 和 filmcraft-cli.exe）', properties: ['openDirectory'],
  });
  const dir = filePaths[0];
  if (!dir) return;
  if (!await available(dir)) throw new Error('请选同时包含 filmcraft.exe 和 filmcraft-cli.exe 的目录。');
  await fs.writeFile(pref, dir, 'utf8');
  return { dir };
}

function attach(win, url, extension) {
  const { app, shell } = require('electron');
  const ipc = win.webContents.ipc;
  let lastProject, busy = false;
  function handle(name, fn) {
    ipc.handle(`filmcraft:${name}`, async (event, ...args) => {
      if (event.senderFrame !== win.webContents.mainFrame || event.senderFrame.url !== url) return;
      try { return await fn(...args); }
      catch (e) { return { error: e.message }; }
    });
  }
  handle('status', async () => ({ dir: await extension.find() }));
  handle('download', () => shell.openExternal('https://getartcraft.com/apps/filmcraft'));
  handle('locate', () => extension.locate(win));
  handle('reveal', () => { if (lastProject) shell.showItemInFolder(lastProject); });
  handle('create', async (source, markers) => {
    if (busy) throw new Error('正在创建工程。');
    busy = true;
    try {
      const dir = await extension.find();
      if (!dir) throw new Error('请先指定 FilmCraft 目录。');
      const result = await createProject(dir, path.join(app.getPath('videos'), 'Dota 解说'), source, markers);
      lastProject = result.project;
      await new Promise((resolve, reject) => {
        const child = spawn(path.join(dir, GUI), [lastProject], { cwd: dir, detached: true, stdio: 'ignore' });
        child.once('error', () => reject(new Error(`请手动打开工程 ${lastProject}`)));
        child.once('spawn', () => { child.unref(); resolve(); });
      });
      return result;
    } finally { busy = false; }
  });
}

module.exports = { attach, createProject, find, locate, available };
