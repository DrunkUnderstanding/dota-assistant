# -*- coding: utf-8 -*-
"""把 data.json 拼成单文件 HTML 报告（图表用 canvas 画）"""
import json
from pathlib import Path

ROOT = Path(r"d:/xqs/dota-assistant")
data = json.loads((ROOT / "tmp_cmp/data.json").read_text(encoding="utf-8"))
DATA_JS = json.dumps(data, ensure_ascii=False)

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>克制数据重跑前后对比</title>
<style>
  :root{
    --bg:#0f1115; --card:#171a21; --line:#262b35; --txt:#e7e9ee; --dim:#9aa3b2;
    --red:#ef5350; --green:#4ade80; --orange:#f5a524; --blue:#5b9cf6; --purple:#a78bfa;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--txt);
       font-family:"Microsoft YaHei","Segoe UI",system-ui,sans-serif}
  .wrap{max-width:1360px;margin:0 auto;padding:32px 36px 56px}
  h1{font-size:26px;margin:0 0 6px;letter-spacing:.5px}
  .sub{color:var(--dim);font-size:13px}
  .sub b{color:var(--txt);font-weight:600}
  .concl{margin-top:20px;display:grid;gap:6px;background:#141821;border-left:3px solid var(--blue);
         border-radius:8px;padding:12px 16px;font-size:13px;line-height:1.6;color:#c9cfdb}
  .concl b{color:var(--blue);margin-right:8px;font-weight:600}
  .cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:24px 0 8px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
  .card .k{color:var(--dim);font-size:12px}
  .card .v{font-size:26px;font-weight:700;margin-top:4px;font-variant-numeric:tabular-nums}
  .card .n{color:var(--dim);font-size:12px;margin-top:2px}
  .tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:14px 0 26px}
  .tile{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
  .tile .k{color:var(--dim);font-size:12px}
  .tile .v{font-size:22px;font-weight:700;margin-top:4px}
  .tile .v small{font-size:12px;color:var(--dim);font-weight:400;margin-left:4px}
  section{margin-top:30px}
  h2{font-size:17px;margin:0 0 4px;display:flex;align-items:center;gap:8px}
  h2 .tag{font-size:11px;color:var(--dim);border:1px solid var(--line);border-radius:99px;padding:1px 8px;font-weight:400}
  .note{color:var(--dim);font-size:12.5px;margin:2px 0 12px;line-height:1.6}
  .panel{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
  canvas{display:block;width:100%;height:auto}
  .legend{display:flex;gap:18px;color:var(--dim);font-size:12px;margin:8px 2px 0;flex-wrap:wrap}
  .legend i{display:inline-block;width:9px;height:9px;border-radius:99px;margin-right:6px;vertical-align:1px}
  .two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
  .kicker{color:var(--dim);font-size:12px}
  .sig{color:var(--orange)}
  .foot{margin-top:36px;color:var(--dim);font-size:12px;border-top:1px solid var(--line);padding-top:14px;line-height:1.7}
</style>
</head>
<body>
<div class="wrap">
  <h1>克制 / 配合数据重跑前后对比</h1>
  <div class="sub">2026-12-03 · 提交 9799566 · 数据源 OpenDota Explorer（超凡入圣~冠绝一世、天梯全英雄选择、≥15 分钟）</div>

  <div class="concl">
    <div><b>结论一</b> 对位结构基本没变：1 284 个可比对位里超 2σ 只有 82 个，完全没变时随机也有约 64 个。</div>
    <div><b>结论二</b> 旧那份 5.8 万局数据每个对位只有 300~600 局，幻影刺客→食人魔、力丸→拉比克等会推荐错方向。</div>
    <div><b>结论三</b> 相对 7.41f 的大变化是英雄自身强度（影魔 +6.1、主宰 −5.5），不是克制关系本身。</div>
  </div>
  <div class="cards" id="cards"></div>
  <div class="tiles" id="tiles"></div>

  <section>
    <h2>① 对位结构基本没变 <span class="tag">11-20 → 12-02</span></h2>
    <div class="note">每个点是一个对位（a 对 b 的胜率优势，点 = logit×25）。横轴是 7.42 头两天那份，纵轴是上线两周后。点越贴近对角线，说明该对位没变。</div>
    <div class="panel"><canvas id="scatter" width="1288" height="560"></canvas>
      <div class="legend">
        <span><i style="background:#5b9cf6"></i>超 2σ（真变了）</span>
        <span><i style="background:#3a4150"></i>2σ 以内（九成以上）</span>
        <span><i style="background:#f5a524"></i>单条 |Δ|≥6 点的大变化</span>
        <span>虚线 = 完全没变</span>
      </div>
    </div>
  </section>

  <section>
    <h2>② 相对 7.41f：变的是英雄自身强度 <span class="tag">84.2 万局 → 72.7 万局</span></h2>
    <div class="note">英雄自身胜率变化，和 7.42 更新日志逐条对得上（主宰剑刃风暴缴械、谜团虚灵体削弱、齐天大圣跳跃加强等）。</div>
    <div class="panel"><canvas id="own" width="1288" height="470"></canvas></div>
  </section>

  <section>
    <h2>③ 7.42a 的沉淀：幻影刺客 / 力丸回落 <span class="tag">头两天 → 两周</span></h2>
    <div class="note">圆点是 7.42 头两天的胜率，箭头指向现在的胜率。误差超过 2σ 的才画成彩色。</div>
    <div class="panel"><canvas id="dumbbell" width="1288" height="780"></canvas></div>
  </section>

  <div class="two">
    <section>
      <h2>④ 当前最强克制（对位局 ≥6000）</h2>
      <div class="panel"><canvas id="counters" width="628" height="440"></canvas></div>
    </section>
    <section>
      <h2>⑤ 最容易被克</h2>
      <div class="panel"><canvas id="weak" width="628" height="440"></canvas></div>
    </section>
  </div>

  <div class="foot">
    脚本：docs/research/counter-compare/compare.py（复用 domain.engine 的 logit + K_VS=400 收缩算法；对位胜率变化按两个独立样本二项标准误判断，超 2σ 才算真变了）。<br>
    「点」= logit × 25，50% 附近的近似百分点；极端对位（如 57%）会略有偏差。旧统计从 build/ 里上一版 zip 解出。
  </div>
</div>
<script>
const D = __DATA__;
const C = {red:'#ef5350',green:'#4ade80',orange:'#f5a524',blue:'#5b9cf6',dim:'#9aa3b2',line:'#262b35',txt:'#e7e9ee'};
const FONT = '"Microsoft YaHei","Segoe UI",sans-serif';

function fmt(n){return n.toLocaleString('en-US');}
function ctxOf(id){
  const cv=document.getElementById(id), dpr=window.devicePixelRatio||1;
  const W=cv.width, H=cv.height;
  cv.width=W*dpr; cv.height=H*dpr; cv.style.height=H+'px';
  const g=cv.getContext('2d'); g.scale(dpr,dpr); g.font='12px '+FONT; return {g,W,H};
}
function axis(g,W,H,pad,xr,yr,xlab,ylab){
  g.strokeStyle=C.line; g.lineWidth=1;
  g.beginPath(); g.moveTo(pad.l,pad.t); g.lineTo(pad.l,H-pad.b); g.lineTo(W-pad.r,H-pad.b); g.stroke();
  g.fillStyle=C.dim; g.textAlign='center';
  for(let v=Math.ceil(xr[0]/2)*2; v<=xr[1]; v+=2){
    const x=pad.l+(v-xr[0])/(xr[1]-xr[0])*(W-pad.l-pad.r);
    g.fillText(v>0?'+'+v:v, x, H-pad.b+18);
  }
  g.textAlign='right';
  for(let v=Math.ceil(yr[0]/2)*2; v<=yr[1]; v+=2){
    const y=H-pad.b-(v-yr[0])/(yr[1]-yr[0])*(H-pad.t-pad.b);
    g.fillText(v>0?'+'+v:v, pad.l-8, y+4);
    g.strokeStyle='rgba(255,255,255,.04)';
    g.beginPath(); g.moveTo(pad.l,y); g.lineTo(W-pad.r,y); g.stroke();
  }
  g.fillStyle=C.dim; g.textAlign='center';
  g.fillText(xlab,(W+pad.l-pad.r)/2,H-6);
  g.save(); g.translate(14,(H+pad.t-pad.b)/2); g.rotate(-Math.PI/2); g.fillText(ylab,0,0); g.restore();
}

/* ---------- cards ---------- */
const cards=document.getElementById('cards');
D.datasets.forEach((d,i)=>{
  const div=document.createElement('div'); div.className='card';
  div.innerHTML=`<div class="k">${i===1?'当时助手在用的那份':(i===0?'上一版本对照':'现在用的（第 92 节）')}</div>
    <div class="v">${fmt(d.matches)} <span style="font-size:13px;color:#9aa3b2">局</span></div>
    <div class="n">${d.label} · patch ${d.patch || '7.41f'}</div>`;
  cards.appendChild(div);
});
const tiles=document.getElementById('tiles');
const sigArr=D.pairs.filter(p=>p.sig);
const flips=D.pairs.filter(p=>Math.abs(p.d)>=6);
const tdata=[
  ['可比对位', D.pairs_meta.n, '对'],
  ['超 2σ 的', D.pairs_meta.sig2, `对（随机约 ${D.pairs_meta.rand2}）`],
  ['超 3σ 的', D.pairs_meta.sig3, '对（随机约 4）'],
  ['单条大变化', flips.length, '个对位 |Δ|≥6 点'],
];
tdata.forEach(([k,v,n])=>{
  const div=document.createElement('div'); div.className='tile';
  div.innerHTML=`<div class="k">${k}</div><div class="v">${fmt(v)}<small>${n}</small></div>`;
  tiles.appendChild(div);
});

/* ---------- scatter ---------- */
(function(){
  const {g,W,H}=ctxOf('scatter');
  const pad={l:56,r:22,t:16,b:34};
  const xs=D.pairs.map(p=>p.dx), ys=D.pairs.map(p=>p.dy);
  const lo=Math.floor(Math.min(...xs,...ys))-1, hi=Math.ceil(Math.max(...xs,...ys))+1;
  const xr=[lo,hi], yr=[lo,hi];
  axis(g,W,H,pad,xr,yr,'7.42 头两天（57 617 局）的对位优势（点）','7.42 两周（727 164 局）的对位优势（点）');
  const X=v=>pad.l+(v-xr[0])/(xr[1]-xr[0])*(W-pad.l-pad.r);
  const Y=v=>H-pad.b-(v-yr[0])/(yr[1]-yr[0])*(H-pad.t-pad.b);
  g.setLineDash([5,5]); g.strokeStyle='rgba(255,255,255,.18)';
  g.beginPath(); g.moveTo(X(lo),Y(lo)); g.lineTo(X(hi),Y(hi)); g.stroke(); g.setLineDash([]);
  // 分色画：先画不显著的，再显著，再翻面
  function dot(p,color,r){ g.fillStyle=color; g.beginPath(); g.arc(X(p.dx),Y(p.dy),r,0,Math.PI*2); g.fill(); }
  D.pairs.forEach(p=>{ if(!p.sig) dot(p,'rgba(154,163,178,.35)',1.6); });
  sigArr.forEach(p=>{ if(Math.abs(p.d)<6) dot(p,'rgba(91,156,246,.9)',2.4); });
  flips.forEach(p=>{ dot(p,C.orange,3.2); });
  // 标注几个翻面
  const labelPairs=[
    ['幻影刺客','食人魔魔法师'],['力丸','拉比克'],['撼地者','干扰者'],['斯温','司夜刺客'],
    ['米拉娜','风行者'],['帕吉','幻影刺客'],['主宰','灰烬之灵'],['敌法师','幻影刺客']
  ];
  g.font='11px '+FONT;
  labelPairs.forEach(([a,b])=>{
    const p=D.pairs.find(q=>q.a===a&&q.b===b);
    if(!p) return;
    g.fillStyle='#ffd08a';
    const x=X(p.dx), y=Y(p.dy);
    const right=x<W-260, up=y>40;
    g.textAlign=right?'left':'right';
    g.fillText(`${a}→${b} ${p.dx>0?'+':''}${p.dx.toFixed(1)}→${p.dy>0?'+':''}${p.dy.toFixed(1)}`,
      right?x+8:x-8, up?y-8:y+16);
  });
})();

/* ---------- own winrate delta (horizontal bars) ---------- */
(function(){
  const {g,W,H}=ctxOf('own');
  const rows=D.own_vs_741f; // 12 down + 12 up
  const pad={l:120,r:70,t:14,b:28};
  const max=Math.max(...rows.map(r=>Math.abs(r.delta)))*1.15;
  const X=v=>pad.l+(v/(2*max)+.5)*(W-pad.l-pad.r);
  const bh=Math.min(16,(H-pad.t-pad.b)/rows.length-3);
  g.strokeStyle=C.line; g.beginPath(); g.moveTo(X(0),pad.t); g.lineTo(X(0),H-pad.b); g.stroke();
  g.fillStyle=C.dim; g.textAlign='center';
  [-6,-4,-2,0,2,4,6].forEach(v=>g.fillText((v>0?'+':'')+v+'点',X(v),H-8));
  g.textAlign='right';
  rows.forEach((r,i)=>{
    const y=pad.t+i*((H-pad.t-pad.b)/rows.length)+2;
    g.fillStyle=C.txt; g.fillText(r.name,pad.l-10,y+bh*0.75);
    const x0=X(0), x1=X(r.delta);
    g.fillStyle=r.delta<0?C.red:C.green;
    g.fillRect(Math.min(x0,x1),y,Math.abs(x1-x0),bh);
    g.textAlign='left';
    g.fillStyle=r.delta<0?'#ff9d9d':'#86efac';
    g.fillText((r.delta>0?'+':'')+r.delta.toFixed(1), Math.max(x0,x1)+6, y+bh*0.75);
    g.textAlign='right';
  });
})();

/* ---------- dumbbell: first days -> now ---------- */
(function(){
  const {g,W,H}=ctxOf('dumbbell');
  const rows=D.vs_first_days.slice().sort((a,b)=>a.delta-b.delta);
  const pad={l:110,r:70,t:16,b:30};
  const vals=rows.flatMap(r=>[r.old,r.new]);
  const lo=Math.floor(Math.min(...vals))-1, hi=Math.ceil(Math.max(...vals))+1;
  const X=v=>pad.l+(v-lo)/(hi-lo)*(W-pad.l-pad.r);
  const step=(H-pad.t-pad.b)/rows.length;
  g.fillStyle=C.dim; g.textAlign='center';
  for(let v=Math.ceil(lo);v<=hi;v+=2) g.fillText(v+'%',X(v),H-8);
  rows.forEach((r,i)=>{
    const y=pad.t+i*step+step/2;
    const sig=Math.abs(r.delta)>2*r.se;
    g.strokeStyle=sig?'rgba(245,165,36,.55)':'rgba(154,163,178,.3)';
    g.lineWidth=2; g.beginPath(); g.moveTo(X(r.old),y); g.lineTo(X(r.new),y); g.stroke();
    g.fillStyle='rgba(154,163,178,.55)'; g.beginPath(); g.arc(X(r.old),y,3,0,Math.PI*2); g.fill();
    g.fillStyle=sig?(r.delta<0?C.red:C.green):'rgba(231,233,238,.55)';
    g.beginPath(); g.arc(X(r.new),y,4,0,Math.PI*2); g.fill();
    g.fillStyle=C.txt; g.textAlign='right'; g.fillText(r.name,pad.l-10,y+4);
    g.textAlign='left';
    g.fillStyle=sig?(r.delta<0?'#ff9d9d':'#86efac'):C.dim;
    g.fillText((r.delta>0?'+':'')+r.delta.toFixed(1),Math.max(X(r.old),X(r.new))+8,y+4);
    g.textAlign='right';
  });
})();

/* ---------- counters bars ---------- */
function bars(id,rows,color){
  const {g,W,H}=ctxOf(id);
  const pad={l:96,r:46,t:12,b:24};
  const max=Math.max(...rows.map(r=>Math.abs(r.v)))*1.2;
  const X=v=>pad.l+(Math.abs(v)/max)*(W-pad.l-pad.r);
  const step=(H-pad.t-pad.b)/rows.length;
  rows.forEach((r,i)=>{
    const y=pad.t+i*step+step/2;
    g.fillStyle=C.txt; g.textAlign='right';
    g.fillText(r.a+' → '+r.b, pad.l-8, y+4);
    g.fillStyle=color; g.fillRect(pad.l,y-6,X(r.v),12);
    g.fillStyle='#ffd08a'; g.textAlign='left';
    g.fillText((r.v>0?'+':'')+r.v.toFixed(1),pad.l+X(r.v)+6,y+4);
  });
}
bars('counters',D.top_counters,C.green);
bars('weak',D.bottom_counters,C.red);
</script>
</body>
</html>
"""
html = HTML.replace("__DATA__", DATA_JS)
out = ROOT / "tmp_cmp/report.html"
out.write_text(html, encoding="utf-8")
print(out)
