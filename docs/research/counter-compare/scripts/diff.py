"""对比新旧两份克制 / 配合统计（用 engine 同一套算法），列出变化最大的英雄和对位。只读，不改数据。"""
from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dota_assistant.domain.engine import K_VS, logit, pct, sigmoid  # noqa: E402

NEW = ROOT / "data/stats_r7-8_d14.json"
OLD = ROOT / "tmp_cmp/old1125.json"
NOV11 = ROOT / "tmp_cmp/old1111.json"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


class M:
    def __init__(self, st):
        self.st = st
        self._vs = {(a, b): (g, w) for a, b, g, w in st["vs"]}
        self._syn = {(min(a, b), max(a, b)): (g, w) for a, b, g, w in st["syn"]}
        games, wins = defaultdict(int), defaultdict(int)
        for (a, _), (g, w) in self._vs.items():
            games[a] += g
            wins[a] += w
        self.games = {h: g // 5 for h, g in games.items()}
        self.base = {h: logit((wins[h] + 50) / (games[h] + 100)) for h in games}

    def adv(self, h, e):
        expect = self.base.get(h, 0) - self.base.get(e, 0)
        g, w = self._vs.get((h, e), (0, 0))
        wr = (w + K_VS * sigmoid(expect)) / (g + K_VS)
        return logit(wr) - expect, g


def heroes():
    raw = json.loads((ROOT / "data/heroes.json").read_text(encoding="utf-8"))
    return {h["id"]: h["name_cn"] for h in raw}


def main():
    new, old = M(load(NEW)), M(load(OLD))
    nov = M(load(NOV11))
    names = heroes()
    ids = sorted(set(new.games) & set(old.games) & set(nov.games), key=lambda h: -new.games.get(h, 0))
    rel = lambda e: sigmoid(e) / (1 - sigmoid(e))  # noqa: E731

    print("== 版本 / 样本 ==")
    for tag, m in (("现在(12-02)", new), ("11-20(7.42)", old), ("11-11(7.41f)", nov)):
        s = m.st
        print(f"  {tag}: {s['matches']} 局  since={s.get('since')} patch={s.get('patch')}")

    # 自身强度：7.41f → 7.42
    print("\n== 自身胜率变化最大（7.41f 11-11 → 现在，百分点，√胜率比加权）==")
    delta = []
    for h in ids:
        if new.games[h] < 2000 or nov.games[h] < 2000:
            continue
        p0, p1 = sigmoid(nov.base[h]), sigmoid(new.base[h])
        wgt = math.sqrt(rel(new.base[h]) * rel(nov.base[h]))
        delta.append((wgt * (p1 - p0), p1 - p0, h))
    delta.sort()
    for d, raw, h in delta[:12]:
        print(f"  降 {names[h]:<10} {raw*100:+6.2f}  胜率 {sigmoid(nov.base[h])*100:5.1f} → {sigmoid(new.base[h])*100:5.1f}  ({new.games[h]} 局)")
    print()
    for d, raw, h in sorted(delta, reverse=True)[:12]:
        print(f"  升 {names[h]:<10} {raw*100:+6.2f}  胜率 {sigmoid(nov.base[h])*100:5.1f} → {sigmoid(new.base[h])*100:5.1f}  ({new.games[h]} 局)")

    # 对位克制：11-20 那份(7.42 头两天) → 现在
    print("\n== 对位克制变化最大（11-20 那份 57k 局 → 现在 727k 局，百分点，局数 ≥300 的两边）==")
    pairs = []
    for (a, b), (g_old, _) in old._vs.items():
        if g_old < 300 or a not in names or b not in names:
            continue
        ao, _ = old.adv(a, b)
        an, gn = new.adv(a, b)
        if gn < 300:
            continue
        pairs.append((pct(an - ao), pct(an), pct(ao), a, b, gn))
    pairs.sort()
    for d, an, ao, a, b, gn in pairs[:10]:
        print(f"  变弱 {names[a]:<9}→{names[b]:<9} {ao:+5.1f} → {an:+5.1f} ({d:+.1f})  {gn} 局")
    print()
    for d, an, ao, a, b, gn in sorted(pairs, reverse=True)[:10]:
        print(f"  变强 {names[a]:<9}→{names[b]:<9} {ao:+5.1f} → {an:+5.1f} ({d:+.1f})  {gn} 局")

    # 几个已知的强克制，看看有没有颠覆
    for a, b in [("幻影刺客", "撼地者"), ("力丸", "帕克"), ("军团指挥官", "敌法师"), ("獸", "幻影刺客"), ("敌法师", "谜团")]:
        ia = next(k for k, v in names.items() if v == a)
        ib = next(k for k, v in names.items() if v == b)
        print(f"\n  {a}→{b}: 11-11 {pct(nov.adv(ia, ib)[0]):+.1f}  11-20 {pct(old.adv(ia, ib)[0]):+.1f}  现在 {pct(new.adv(ia, ib)[0]):+.1f}（{new.adv(ia, ib)[1]} 局）")

    # 每个英雄的整体克制强度（对全部敌人的平均）变化
    print("\n== 整体克制强度变化（平均每个对位，百分点）==")
    agg = []
    for h in ids:
        if new.games[h] < 2000:
            continue
        ao = [pct(old.adv(h, e)[0]) for e in ids if e != h and old._vs.get((h, e), (0, 0))[0] >= 100]
        an = [pct(new.adv(h, e)[0]) for e in ids if e != h and new._vs.get((h, e), (0, 0))[0] >= 100]
        if ao and an:
            agg.append((sum(an) / len(an) - sum(ao) / len(ao), h))
    agg.sort()
    for d, h in agg[:8]:
        print(f"  克得没以前狠 {names[h]:<10} {d:+.2f}")
    print()
    for d, h in sorted(agg, reverse=True)[:8]:
        print(f"  克得比以前狠 {names[h]:<10} {d:+.2f}")


if __name__ == "__main__":
    main()
