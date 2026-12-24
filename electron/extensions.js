// 助手随包登记的可选扩展。网页只提交扩展 ID，下载地址、摘要、安装位置都由主进程决定。
const path = require('node:path');
const fs = require('node:fs/promises');
const { createHash } = require('node:crypto');
const { promisify } = require('node:util');
const { spawn } = require('node:child_process');
const execFile = promisify(require('node:child_process').execFile);

function catalog(home) {
  const filmcraft = require('./filmcraft');
  const pref = path.join(home, 'filmcraft-dir.txt');
  const version = '0.21.1';
  const folder = `filmcraft-${version}-windows-x64-portable`;
  const target = path.join(home, 'extensions', 'filmcraft', version);
  return [{
    id: 'filmcraft', title: '录像解说', product: 'FilmCraft', page: '/commentary.html',
    description: '预览本机录像，添加解说备注，导入对线和死亡标记，在独立音轨录制旁白。',
    version, folder, target, bytes: 122961678,
    url: `https://github.com/storytold/filmcraft/releases/download/v${version}/${folder}.zip`,
    sha256: 'f30e9b77f48a443ad7a226b2a61e7eae12cb72a7cfa242213a768f46f6a14890',
    supported: process.platform === 'win32' && process.arch === 'x64',
    find: () => filmcraft.find(pref, target),
    locate: win => filmcraft.locate(win, pref),
    available: filmcraft.available,
    // 官方便携包默认在程序旁边写偏好和恢复数据。按包内说明改用独立的 AppData 目录。
    prepare: dir => fs.unlink(path.join(dir, 'portable.txt')),
    preload: 'commentary-preload.js', attach: filmcraft.attach,
  }];
}

const RECEIPT = '.dota-install.json';

async function owned(ext) {
  try {
    const stat = await fs.lstat(ext.target);
    if (!stat.isDirectory() || stat.isSymbolicLink()) return false;
    const record = JSON.parse(await fs.readFile(path.join(ext.target, RECEIPT), 'utf8'));
    return record.sha256 === ext.sha256 && Array.isArray(record.files) ? record : false;
  } catch { return false; }
}

// Windows 自带 curl 读取用户的 HTTPS_PROXY。禁用自定义配置，重定向也只允许 HTTPS。
async function* download(url, signal) {
  const child = spawn(path.join(process.env.SystemRoot, 'System32', 'curl.exe'),
    ['-q', '--proto', '=https', '--connect-timeout', '20', '--speed-limit', '4096', '--speed-time', '45',
      '--fail', '--silent', '--location', url],
    { windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'], signal });
  const done = new Promise(resolve => {
    child.once('error', resolve);
    child.once('close', code => resolve(code === 0 ? null : new Error(`官方下载中断（curl ${code}）。`)));
  });
  try {
    yield* child.stdout;
    const error = await done;
    if (error) throw error;
  } finally {
    if (child.exitCode === null) child.kill();
  }
}

async function install(ext, fetchPackage, signal, progress) {
  if (!ext.supported) throw new Error('当前平台请手动选择已安装的目录。');
  const parent = path.dirname(ext.target);
  await fs.mkdir(parent, { recursive: true });
  const stage = await fs.mkdtemp(path.join(parent, '.install-'));
  try {
    const zip = path.join(stage, 'package.zip');
    signal.throwIfAborted();
    const hash = createHash('sha256');
    const handle = await fs.open(zip, 'wx');
    let total = 0, last = -1;
    try {
      for await (const chunk of fetchPackage(ext.url, signal)) {
        signal.throwIfAborted();
        total += chunk.length;
        if (total > ext.bytes) throw new Error('下载大小与官方包不符。');
        hash.update(chunk);
        await handle.writeFile(chunk);
        const percent = Math.floor(total * 100 / ext.bytes);
        if (percent !== last) progress(percent);
        last = percent;
      }
    } finally { await handle.close(); }
    if (total !== ext.bytes || hash.digest('hex') !== ext.sha256) {
      throw new Error('安装包校验失败，已停止安装，请重试。');
    }
    signal.throwIfAborted();
    await execFile(path.join(process.env.SystemRoot, 'System32', 'tar.exe'), ['-xf', zip, '-C', stage],
      { windowsHide: true, timeout: 90000, signal });
    const dir = path.join(stage, ext.folder);
    if (!await ext.available(dir)) throw new Error('缺少扩展程序，未完成安装。');
    await ext.prepare?.(dir);
    const files = await fs.readdir(dir);
    await fs.writeFile(path.join(dir, RECEIPT), JSON.stringify({ sha256: ext.sha256, files }), { flag: 'wx' });
    signal.throwIfAborted();
    await fs.rename(dir, ext.target);
  } finally {
    await fs.rm(stage, { recursive: true, force: true, maxRetries: 2 });
  }
}

async function remove(ext, trash) {
  const receipt = await owned(ext);
  if (!receipt) throw new Error('只能卸载由助手安装的扩展。');
  const entries = await fs.readdir(ext.target, { withFileTypes: true });
  if (entries.some(e => !e.isFile() || (e.name !== RECEIPT && !receipt.files.includes(e.name)))) {
    throw new Error('扩展目录中还有其他文件，为保护个人数据已停止卸载。');
  }
  await trash(ext.target);
}

function register(panel, server) {
  const { app, dialog, shell } = require('electron');
  const wc = panel.webContents;
  const entries = catalog(app.getPath('userData'));
  const jobs = new Map();
  panel.once('closed', () => { for (const job of jobs.values()) job.abort(); });
  wc.ipc.handle('extensions:manage', async (event, action, id) => {
    if (event.senderFrame !== wc.mainFrame || event.senderFrame.url.split('#')[0] !== `${server}/panel.html`) return;
    try {
      if (action === 'list') return await Promise.all(entries.map(async ext => {
        const { title, product, page, description, id, bytes, version, supported } = ext;
        const dir = await ext.find();
        return { title, product, page, description, id, bytes, version, supported, dir,
          managed: !!await owned(ext), activeManaged: dir === ext.target };
      }));
      const ext = entries.find(e => e.id === id);
      if (!ext) throw new Error('未知扩展。');
      if (action === 'cancel') { jobs.get(id)?.abort(); return; }
      if (jobs.has(id)) throw new Error('扩展正在处理中。');
      const controller = new AbortController();
      jobs.set(id, controller);
      try {
        if (action === 'locate') return await ext.locate(panel);
        if (action === 'install') {
          if (await ext.find()) return;
          const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(600000)]);
          await install(ext, download, signal, percent => {
            if (!wc.isDestroyed()) wc.send('extensions:progress', id, percent);
          });
        } else if (action === 'remove' && await owned(ext)) {
          const { response } = await dialog.showMessageBox(panel, {
            type: 'question', message: `卸载助手安装的 ${ext.product} ${ext.version}？`,
            detail: `只将下列目录移到回收站。保留录像、工程和外部安装。\n${ext.target}`,
            buttons: ['取消', '卸载'], defaultId: 0, cancelId: 0,
          });
          if (response === 1) await remove(ext, dir => shell.trashItem(dir));
        } else throw new Error('不支持此操作。');
      } catch (err) {
        if (controller.signal.aborted) return { cancelled: true };
        throw err;
      } finally { jobs.delete(id); }
    } catch (err) { return { error: err.message }; }
  });
  return url => entries.find(ext => url === server + ext.page);
}

module.exports = { register, catalog, install, remove, owned };
