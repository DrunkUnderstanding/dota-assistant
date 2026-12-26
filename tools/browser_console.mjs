// 无头浏览器里打开几个页面，收控制台报错（重构门禁 G6，由 tools/browser_check.py 调用）。
// 用法：node tools/browser_console.mjs <调试端口> <秒数> <url> [url ...]
// 输出一行 JSON：[{url, errors: [...], warnings: [...], text: 页面文字长度, sample: 开头一段文字}]
const [port, seconds, ...urls] = process.argv.slice(2);
const base = `http://127.0.0.1:${port}`;

async function openPage(url) {
  const t = await (await fetch(`${base}/json/new?about:blank`, { method: 'PUT' })).json();
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener('open', r));
  const page = { url, errors: [], warnings: [], text: 0, ws, id: 0, waits: new Map(), target: t.id };
  page.send = (method, params = {}) => new Promise((resolve) => {
    const id = ++page.id;
    page.waits.set(id, resolve);
    ws.send(JSON.stringify({ id, method, params }));
  });
  ws.addEventListener('message', (e) => {
    const m = JSON.parse(e.data);
    if (m.id && page.waits.has(m.id)) { page.waits.get(m.id)(m.result ?? m.error); page.waits.delete(m.id); return; }
    if (m.method === 'Runtime.exceptionThrown') {
      const d = m.params.exceptionDetails;
      page.errors.push(`未捕获异常：${d.exception?.description ?? d.text}（${d.url ?? ''}:${d.lineNumber}）`);
    } else if (m.method === 'Runtime.consoleAPICalled') {
      const text = m.params.args.map((a) => a.value ?? a.description ?? a.type).join(' ');
      if (m.params.type === 'error' || m.params.type === 'assert') page.errors.push(`console.${m.params.type}：${text}`);
      else if (m.params.type === 'warning') page.warnings.push(`console.warn：${text}`);
    } else if (m.method === 'Log.entryAdded') {
      const en = m.params.entry;
      const line = `${en.source}：${en.text}${en.url ? `（${en.url}）` : ''}`;
      if (en.level === 'error') page.errors.push(line);
      else if (en.level === 'warning') page.warnings.push(line);
    }
  });
  await page.send('Runtime.enable');
  await page.send('Log.enable');
  await page.send('Page.enable');
  await page.send('Page.navigate', { url });
  return page;
}

const pages = [];
for (const url of urls) pages.push(await openPage(url));
await new Promise((r) => setTimeout(r, Number(seconds) * 1000));
for (const p of pages) {
  const r = await p.send('Runtime.evaluate', { expression: 'document.body ? document.body.innerText : null', returnByValue: true });
  const body = r?.result?.value;
  p.text = typeof body === 'string' ? body.length : -1;
  p.sample = typeof body === 'string' ? body.replace(/\s+/g, ' ').slice(0, 160) : '';
  // 页面有文字也可能看不见输入框。头像和名字必须都在编辑格内，避免被叠加层的固定尺寸裁掉。
  if (new URL(p.url).pathname === '/panel.html') {
    const check = await p.send('Runtime.evaluate', { expression: `(() => {
      const inputs = [...document.querySelectorAll('.team .slots input')];
      return inputs.length === 10 && inputs.every((input) => {
        const slot = input.parentElement.getBoundingClientRect();
        const field = input.getBoundingClientRect();
        const art = input.parentElement.querySelector('.slot-art')?.getBoundingClientRect();
        return art && art.height > 0 && field.height > 0 && field.width > 0 &&
          field.top >= art.bottom - 1 && field.bottom <= slot.bottom + 1 && field.right <= slot.right + 1;
      });
    })()`, returnByValue: true });
    if (check.result?.value !== true) p.errors.push('阵容编辑区缺少格子，或英雄名输入框被裁掉');
    // 只试筛选和取消，不提交到正在回放的阵容。
    const picker = await p.send('Runtime.evaluate', { expression: `(async () => {
      const heroes = await (await fetch('/api/heroes')).json();
      document.querySelector('.draft-slot:not(.has-hero) .slot-art').click();
      const dialog = document.querySelector('#hero-picker');
      const ids = () => [...dialog.querySelectorAll('#picker-grid button')].map(b => Number(b.dataset.id));
      if (!dialog.open || !heroes.length || ids().length !== heroes.length) return false;
      for (const attr of ['str', 'agi', 'int', 'all']) {
        dialog.querySelector('[data-attr="' + attr + '"]').click();
        const expected = heroes.filter(h => h.attr === attr);
        const actual = new Set(ids());
        if (actual.size !== expected.length || !expected.every(h => actual.has(h.id))) return false;
      }
      const pa = heroes.find(h => h.name === '幻影刺客');
      dialog.querySelector('[data-attr="' + (pa.attr === 'agi' ? 'str' : 'agi') + '"]').click();
      const search = dialog.querySelector('#picker-search');
      search.value = 'PA';
      search.dispatchEvent(new Event('input'));
      if (ids().length) return false;
      dialog.querySelector('[data-attr="' + pa.attr + '"]').click();
      const ok = ids().length === 1 && ids()[0] === pa.id;
      dialog.querySelector('#picker-close').click();
      return ok && !dialog.open;
    })()`, awaitPromise: true, returnByValue: true });
    if (picker.result?.value !== true) p.errors.push('阵容编辑区无法按属性选择、叠加简称搜索或关闭选人窗口');
  }
  p.ws.close();
  // 关掉标签页：页面的 SSE 长连接占着浏览器对同一主机的 6 条连接，不关下一批页面加载不出来（browser_check.py 分批开）
  await fetch(`${base}/json/close/${p.target}`).catch(() => {});
}
console.log(JSON.stringify(pages.map(({ url, errors, warnings, text, sample }) => ({ url, errors, warnings, text, sample }))));
process.exit(0);
