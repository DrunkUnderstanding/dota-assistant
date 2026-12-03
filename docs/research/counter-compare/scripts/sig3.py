"""7.41f(11-11) → 现在：自身胜率、英雄整体克制、单个对位翻面（都带误差）。"""
from __future__ import annotations
import json, math, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dota_assistant.domain.engine import K_VS, logit, sigmoid  # noqa: E402


class M:
    def __init__(self, st):
        self._vs = {(a, b): (g, w) for a, b, g, w in st["vs"]}
        gs, ws = defaultdict(int), defaultdict(int)
        for (a, _), (g, w) in self._vs.items():
            gs[a] += g; ws[a] += w
        self.games = {h: g // 5 for h, g in gs.items()}
        self.base = {h: logit((ws[h] + 50) / (gs[h] + 100)) for h in gs}

    def adv(self, h, e):
        expect = self.base.get(h, 0) - self.base.get(e, 0)
        g, w = self._vs.get((h, e), (0, 0))
        if not g: return 0.0, 0, 0.0
        return logit((w + K_VS * sigmoid(expect)) / (g + K_VS)) - expect, g, w / g


ld = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))  # noqa: E731
new, nov = M(ld(ROOT / "data/stats_r7-8_d14.json")), M(ld(ROOT / "tmp_cmp/old1111.json"))
nm = {h["id"]: h["name_cn"] for h in ld(ROOT / "data/heroes.json")}
ids = [h for h in new.games if h in nov.games and new.games[h] >= 2000 and nov.games[h] >= 2000]

print("== 单个对位翻面（7.41f → 现在；两边都 ≥4000 局，|Δ| 最大 14 条）==")
rows = []
for (a, b) in [(a, b) for (a, b) in new._vs if a < b]:
    cn, gn, pn = new.adv(a, b); co, go, po = nov.adv(a, b)
    if gn < 4000 or go < 4000: continue
    se = math.sqrt(pn*(1-pn)/gn + po*(1-po)/go) * 100
    rows.append(((pn-po)*100, se, co, cn, a, b, go, gn))
rows.sort()
for d, se, co, cn, a, b, go, gn in rows[:7]:
    print(f"  {nm[a]:<9}→{nm[b]:<9} {co*100:+5.1f} → {cn*100:+5.1f} ({d:+5.1f}±{1.96*se:.1f})  {go}/{gn}")
print()
for d, se, co, cn, a, b, go, gn in rows[::-1][:7]:
    print(f"  {nm[a]:<9}→{nm[b]:<9} {co*100:+5.1f} → {cn*100:+5.1f} ({d:+5.1f}±{1.96*se:.1f})  {go}/{gn}")

print("\n== 英雄整体克制强度（7.41f → 现在，对全部对位加权平均）==")
out = []
for h in ids:
    ds, tot = [], 0
    for e in ids:
        if e == h: continue
        cn, gn, pn = new.adv(h, e); co, go, po = nov.adv(h, e)
        if gn < 1500 or go < 1500: continue
        ds.append(((pn-po)*100, pn*(1-pn)/gn + po*(1-po)/go, gn)); tot += gn
    if len(ds) < 60 or not tot: continue
    m = sum(d*g for d, _, g in ds) / tot
    se = math.sqrt(sum((g/tot)**2*var*1e4 for _, var, g in ds))
    out.append((m/se, m, se, h, len(ds)))
out.sort()
for z, m, se, h, n in [r for r in out if r[0] < -2][:8]:
    print(f"  克制变弱 {nm[h]:<10} {m:+5.2f}±{1.96*se:.2f} (z={z:+.1f})")
for z, m, se, h, n in [r for r in out if r[0] > 2][::-1][:8]:
    print(f"  克制变强 {nm[h]:<10} {m:+5.2f}±{1.96*se:.2f} (z={z:+.1f})")

print("\n== 自身胜率排名前 15（现在，7.42 上线以来）==")
rank = sorted(ids, key=lambda h: -sigmoid(new.base[h]))[:15]
for i, h in enumerate(rank, 1):
    old = sigmoid(nov.base[h]) * 100
    print(f"  {i:2d}. {nm[h]:<10} {sigmoid(new.base[h])*100:5.1f}%  (7.41f {old:5.1f}%)")
print("== 掉得最多的 10 个（7.41f → 现在，百分点）==")
d_ = sorted(((sigmoid(new.base[h])-sigmoid(nov.base[h]))*100, h) for h in ids)
for d, h in d_[:10]:
    print(f"  {nm[h]:<10} {d:+5.1f}  ({new.games[h]} 局)")
print("== 涨得最多的 10 个 ==")
for d, h in d_[::-1][:10]:
    print(f"  {nm[h]:<10} {d:+5.1f}  ({new.games[h]} 局)")
