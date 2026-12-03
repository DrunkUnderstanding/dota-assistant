"""按英雄汇总：对位平均变化是否显著（配对，按对位局数加权）；以及 7.42a 改动英雄的自身胜率变化。"""
from __future__ import annotations
import json, math, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dota_assistant.domain.engine import K_VS, logit, sigmoid  # noqa: E402


class M:
    def __init__(self, st):
        self.st = st
        self._vs = {(a, b): (g, w) for a, b, g, w in st["vs"]}
        gs, ws = defaultdict(int), defaultdict(int)
        for (a, _), (g, w) in self._vs.items():
            gs[a] += g; ws[a] += w
        self.games = {h: g // 5 for h, g in gs.items()}
        self.base = {h: logit((ws[h] + 50) / (gs[h] + 100)) for h in gs}

    def adv(self, h, e):
        expect = self.base.get(h, 0) - self.base.get(e, 0)
        g, w = self._vs.get((h, e), (0, 0))
        if not g:
            return 0.0, 0, 0.0
        wr = (w + K_VS * sigmoid(expect)) / (g + K_VS)
        return logit(wr) - expect, g, w / g


ld = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))  # noqa: E731
new, old = M(ld(ROOT / "data/stats_r7-8_d14.json")), M(ld(ROOT / "tmp_cmp/old1125.json"))
nm = {h["id"]: h["name_cn"] for h in ld(ROOT / "data/heroes.json")}
ids = [h for h in new.games if h in old.games and new.games[h] >= 2000]

print("== 每个英雄：对位变化（11-20 → 现在，按对位局数加权平均）+ 自身胜率变化 ==")
rows = []
for h in ids:
    ds, ws, ns = [], [], []
    for e in ids:
        if e == h: continue
        cn, gn, pn = new.adv(h, e); co, go, po = old.adv(h, e)
        if gn < 1000 or go < 200: continue
        d = (pn - po) * 100
        se2 = (pn * (1 - pn) / gn + po * (1 - po) / go) * 1e4
        ds.append((d, se2, gn)); ns.append((d, gn))
    if len(ds) < 60: continue
    tot = sum(g for _, g in ns)
    mean = sum(d * g for d, g in ns) / tot
    
    # 加权平均的近似标准误：各对位取 1，按局数权重
    se = math.sqrt(sum((g / tot) ** 2 * se2 for _, se2, g in ds))
    dp = (sigmoid(new.base[h]) - sigmoid(old.base[h])) * 100
    rows.append((mean / se, mean, se, dp, h, len(ds)))

rows.sort()
print("-- 克制整体变弱（z < -2）--")
for z, m, se, dp, h, n in [r for r in rows if r[0] < -2][:10]:
    print(f"  {nm[h]:<10} {m:+5.2f}±{1.96*se:.2f} 点  (z={z:+.1f}, {n} 个对位)  自身 {dp:+.1f}")
print("-- 克制整体变强（z > 2）--")
for z, m, se, dp, h, n in [r for r in rows if r[0] > 2][::-1][:10]:
    print(f"  {nm[h]:<10} {m:+5.2f}±{1.96*se:.2f} 点  (z={z:+.1f}, {n} 个对位)  自身 {dp:+.1f}")
print(f"-- 其余 {len([r for r in rows if abs(r[0])<=2])} 个英雄克制整体变化在误差内 --")

print("\n== 7.42a 改到的英雄：自身胜率 7.42头两天 → 现在 ==")
patched = ["主宰","变体精灵","幻影长矛手","沙王","斯温","莉娜","暗影萨满","力丸","瘟疫 necro","兽王","虚空假面","冥魂大帝","幻影刺客","戴泽","全能骑士","哈斯卡","育母蜘蛛","矮人直升机","狼人","酒仙","暗影恶魔","独行德鲁伊","混沌骑士","米波","娜迦海妖","维萨吉","美杜莎","巨魔战将","伐木机","钢背兽","亚巴顿","天涯墨客","电炎绝手","獸","凯"]
for h in ids:
    n = nm[h]
    if n in patched:
        dp = (sigmoid(new.base[h]) - sigmoid(old.base[h])) * 100
        print(f"  {n:<10} {dp:+5.2f}  胜率 {sigmoid(old.base[h])*100:5.1f} → {sigmoid(new.base[h])*100:5.1f}  ({new.games[h]} 局)")
