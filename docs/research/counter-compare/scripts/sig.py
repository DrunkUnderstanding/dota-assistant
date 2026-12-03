"""新旧克制数据的显著性对比：算标准误 / z，分清「真变了」和「样本小被收缩」。只读。"""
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
OLD = ROOT / "tmp_cmp/old1125.json"      # 11-20，7.42 头两天 57 617 局
NOV11 = ROOT / "tmp_cmp/old1111.json"    # 11-11，7.41f 84 万局


class M:
    def __init__(self, st):
        self.st = st
        self._vs = {(a, b): (g, w) for a, b, g, w in st["vs"]}
        games, wins = defaultdict(int), defaultdict(int)
        for (a, _), (g, w) in self._vs.items():
            games[a] += g
            wins[a] += w
        self.games = {h: g // 5 for h, g in games.items()}
        self.base = {h: logit((wins[h] + 50) / (games[h] + 100)) for h in games}

    def adv(self, h, e):
        expect = self.base.get(h, 0) - self.base.get(e, 0)
        g, w = self._vs.get((h, e), (0, 0))
        if not g:
            return 0.0, 0, 0.0
        wr = (w + K_VS * sigmoid(expect)) / (g + K_VS)
        return logit(wr) - expect, g, w / g


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def names():
    raw = json.loads((ROOT / "data/heroes.json").read_text(encoding="utf-8"))
    return {h["id"]: h["name_cn"] for h in raw}


def pair_changes(m_new, m_old, names, min_new, min_old):
    """(a→b) 对位胜率原值的变化 + 标准误（两个独立样本的二项比较）。只返回 a<b 一次"""
    out = []
    for (a, b) in list(m_new._vs):
        if a >= b:
            continue
        an, gn, pn = m_new.adv(a, b)
        ao, go, po = m_old.adv(a, b)
        if gn < min_new or go < min_old:
            continue
        se = math.sqrt(pn * (1 - pn) / gn + po * (1 - po) / go) * 100
        d = (pn - po) * 100
        out.append((d, se, a, b, go, gn))
    return out


def main():
    new, old, nov = M(load(NEW)), M(load(OLD)), M(load(NOV11))
    nm = names()
    print(f"新 {new.st['matches']} 局 / 11-20 {old.st['matches']} 局 / 11-11(7.41f) {nov.st['matches']} 局")

    for tag, m_old, min_old in (("11-20(7.42 头两天)", old, 300), ("11-11(7.41f)", nov, 2000)):
        rows = pair_changes(new, m_old, nm, 2000, min_old)
        sig = [r for r in rows if abs(r[0]) > 2 * r[1]]
        print(f"\n== 对位变化 {tag}：可比 {len(rows)} 对，变化超 2 倍误差 {len(sig)} 对 ==")
        sig.sort()
        for d, se, a, b, go, gn in sig[:12]:
            print(f"  变弱 {nm[a]:<9}→{nm[b]:<9} {pct(m_old.adv(a,b)[0]):+5.1f} → {pct(new.adv(a,b)[0]):+5.1f}  Δ{d:+5.1f}±{1.96*se:.1f}  局 {go}/{gn}")
        print("  ……")
        for d, se, a, b, go, gn in sig[::-1][:12]:
            print(f"  变强 {nm[a]:<9}→{nm[b]:<9} {pct(m_old.adv(a,b)[0]):+5.1f} → {pct(new.adv(a,b)[0]):+5.1f}  Δ{d:+5.1f}±{1.96*se:.1f}  局 {go}/{gn}")
        # 按英雄汇总：胜率加权平均的对位变化（每个英雄 × 每个敌人）
        agg = defaultdict(list)
        for d, se, a, b, go, gn in rows:
            agg[a].append(d)
            agg[b].append(-d)
        tot = sorted(((sum(v) / len(v), k, len(v)) for k, v in agg.items() if len(v) >= 60))
        print(f"  —— 对全部对位平均变化最大的英雄（每个英雄 ≥60 个可比对位）——")
        for v, k, n in tot[:8]:
            print(f"    克得没以前狠 {nm[k]:<10} {v:+5.2f} 点（{n} 个对位）")
        for v, k, n in tot[::-1][:8]:
            print(f"    克得比以前狠 {nm[k]:<10} {v:+5.2f} 点（{n} 个对位）")


if __name__ == "__main__":
    main()
