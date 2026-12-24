// node --test tests/extensions.test.cjs。安装测试只用临时目录和本地生成的小压缩包。
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const { catalog, install, remove, owned } = require('../electron/extensions');

async function fixture(t) {
  const home = await fs.mkdtemp(path.join(os.tmpdir(), 'dota-ext-test-'));
  t.after(() => fs.rm(home, { recursive: true, force: true }));
  const [ext] = catalog(home);
  return { home, ext: { ...ext, supported: true } };
}

test('校验失败或取消时不留下半成品', async t => {
  const { ext } = await fixture(t);
  ext.bytes = 3;
  const controller = new AbortController();
  const attempt = () => install(ext, () => [Buffer.from('bad')], controller.signal, () => {});
  await assert.rejects(attempt, /校验失败/);
  controller.abort();
  await assert.rejects(attempt, { name: 'AbortError' });
  assert.deepEqual(await fs.readdir(path.dirname(ext.target)), []);
});

test('外部目录没有安装记录，不能卸载', async t => {
  const { ext } = await fixture(t);
  await fs.mkdir(ext.target, { recursive: true });
  await fs.writeFile(path.join(ext.target, 'filmcraft.exe'), 'external');
  await assert.rejects(remove(ext, assert.fail), /只能卸载/);
});

test('Windows 安装、发现、卸载，保留用户文件', { skip: process.platform !== 'win32' }, async t => {
  const { home, ext } = await fixture(t);
  const dir = path.join(home, ext.folder);
  await fs.mkdir(dir);
  for (const name of ['filmcraft.exe', 'filmcraft-cli.exe', 'portable.txt']) {
    await fs.writeFile(path.join(dir, name), 'fixture');
  }
  const zip = path.join(home, 'sample.zip');
  execFileSync(path.join(process.env.SystemRoot, 'System32', 'tar.exe'), ['-acf', zip, '-C', home, ext.folder]);
  const data = await fs.readFile(zip);
  ext.bytes = data.length;
  ext.sha256 = createHash('sha256').update(data).digest('hex');
  const events = [];
  await install(ext, () => [data], new AbortController().signal, n => events.push(n));
  assert.equal(events.at(-1), 100);
  assert.equal(await ext.find(), ext.target);
  assert.ok(await owned(ext));
  assert.ok(!(await fs.readdir(ext.target)).includes('portable.txt'));
  const personal = path.join(ext.target, 'my.fcproj');
  await fs.writeFile(personal, 'keep');
  await assert.rejects(remove(ext, assert.fail), /个人数据/);
  await fs.rename(personal, path.join(home, 'saved.fcproj'));
  await remove(ext, target => fs.rename(target, path.join(home, 'trash')));
  assert.equal(await owned(ext), false);
  assert.equal(await fs.readFile(path.join(home, 'saved.fcproj'), 'utf8'), 'keep');
});
