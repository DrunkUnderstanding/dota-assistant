"""新旧克制 / 配合统计对比（用 engine 同一套算法：logit 空间、K_VS 收缩）。

用法：python docs/research/counter-compare/compare.py [--old 旧统计.json] [--base 7.41f统计.json]
默认旧文件从 build/ 里的上一版 zip 解出来（没有就跳过），基础版本用最新一版 7.41f 的包里那份。
只读，不改数据；结论见同目录 README.md。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from dota_assistant.domain.engine import K_VS, logit, pct, sigmoid  # noqa: E402

NEW = ROOT / "data/stats_r7-8_d14.json"
HEROES = ROOT / "data/heroes.json"


class Model:
    """只留对比要用的部分：自身强度、对位优势；算法和 Engine 一致"""

    def __init__(self, stats: dict):
        self.stats = stats
        self._vs = {(a, b): (g, w) for a, b, g, w in stats["vs"]}
        games, wins = defaultdict(int), defaultdict(int)
        for (a, _), (g, w) in self._vs.items():
            games[a] += g
            wins[a] += w
        self.games = {h: g // 5 for h, g in games.items()}
        self.base = {h: logit((wins[h] + 50) / (games[h] + 100)) for h in games}

    def adv(self, h: int, e: int) -> tuple[float, int, float]:
        """(对位优势 logit, 局数, 原始胜率)"""
        expect = self.base.get(h, 0) - self.base.get(e, 0)
        g, w = self._vs.get((h, e), (0, 0))
        if not g:
            return 0.0, 0, 0.0
        wr = (w + K_VS * sigmoid(expect)) / (g + K_VS)
        return logit(wr) - expect, g, w / g


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def stats_from_zip(zip_path: Path) -> dict | None:
    """从打包产物里抠出 stats_r7-8_d14.json；文件可能用了历史编码的名字，按后缀找"""
    if not zip_path.exists():
        return None
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if n.endswith("stats_r7-8_d14.json"):
                return json.loads(z.read(n))
    return None


def names() -> dict[int, str]:
    return {h["id"]: h["name_cn"] for h in load(HEROES)}


def pair_rows(new: Model, old: Model, min_new: int, min_old: int):
    """a<b 的每个对位：原始胜率变化、标准误（两个独立样本二项）"""
    out = []
    for a, b in [(a, b) for a, b in new._vs if a < b]:
        an, gn, pn = new.adv(a, b)
        ao, go, po = old.adv(a, b)
        if gn < min_new or go < min_old:
            continue
        se = math.sqrt(pn * (1 - pn) / gn + po * (1 - po) / go) * 100
        out.append(((pn - po) * 100, se, an, ao, a, b, go, gn))
    return out


def heroes_delta(new: Model, old: Model, min_new: int, min_old: int):
    """每个英雄对全部可比对位的加权平均变化 + 标准误（两边自身胜率也一起算）"""
    ids = [h for h in new.games if h in old.games and new.games[h] >= min_new and old.games[h] >= min_old]
    out = []
    for h in ids:
        ds, tot = [], 0
        for e in ids:
            if e == h:
                continue
            _, gn, pn = new.adv(h, e)
            _, go, po = old.adv(h, e)
            if gn < max(1000, min_new // 2) or go < min_old:
                continue
            ds.append(((pn - po) * 100, pn * (1 - pn) / gn + po * (1 - po) / go, gn))
            tot += gn
        if len(ds) < 60 or not tot:
            continue
        mean = sum(d * g for d, _, g in ds) / tot
        se = math.sqrt(sum((g / tot) ** 2 * var * 1e4 for _, var, g in ds))
        dp = (sigmoid(new.base[h]) - sigmoid(old.base[h])) * 100
        out.append((mean / se, mean, se, dp, h, len(ds)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", type=Path, default=None, help="上一份 7.42 统计（默认从 build/ 的上一版 zip 解）")
    ap.add_argument("--base", type=Path, default=None, help="7.41f 统计（默认从 11-11 的 zip 解）")
    args = ap.parse_args()

    new = Model(load(NEW))
    old_st = load(args.old) if args.old else stats_from_zip(ROOT / "build/Dota选人助手-20261125-adf7c7d.zip")
    base_st = load(args.base) if args.base else stats_from_zip(ROOT / "build/dota-assistant-20261111-a6ff3e2.zip")
    nm = names()
    print(f"新：{new.stats['matches']} 局  patch={new.stats.get('patch')}")

    if old_st:
        old = Model(old_st)
        print(f"旧（7.42 头两天）：{old.stats['matches']} 局  patch={old.stats.get('patch')}")
        rows = pair_rows(new, old, 2000, 300)
        sig = [r for r in rows if abs(r[0]) > 2 * r[1]]
        print(f"\n== 对位变化（旧 → 新）：可比 {len(rows)} 对，超 2σ {len(sig)} 对"
              f"（完全没变时随机约 {round(len(rows) * 0.05)} 对）==")
        sig.sort()
        for d, se, an, ao, a, b, go, gn in sig[:10]:
            print(f"  {nm[a]:<9}→{nm[b]:<9} {pct(ao):+5.1f} → {pct(an):+5.1f}  Δ{d:+5.1f}±{1.96 * se:.1f}  局 {go}/{gn}")
        for d, se, an, ao, a, b, go, gn in sig[::-1][:10]:
            print(f"  {nm[a]:<9}→{nm[b]:<9} {pct(ao):+5.1f} → {pct(an):+5.1f}  Δ{d:+5.1f}±{1.96 * se:.1f}  局 {go}/{gn}")

        print("\n== 英雄整体克制变化（负 = 克制没以前狠）==")
        agg = heroes_delta(new, old, 2000, 100)
        agg.sort()
        for z, m, se, dp, h, n in [r for r in agg if abs(r[0]) > 2][:8]:
            print(f"  {nm[h]:<10} {m:+5.2f}±{1.96 * se:.2f} 点 (z={z:+.1f})  自身 {dp:+.1f}")

        print("\n== 7.42a 改到的英雄：旧 → 新 自身胜率 ==")
        patched = {"主宰", "变体精灵", "幻影长矛手", "沙王", "斯温", "莉娜", "暗影萨满", "力丸", "兽王", "虚空假面",
                   "冥魂大帝", "幻影刺客", "戴泽", "全能骑士", "哈斯卡", "育母蜘蛛", "矮人直升机", "狼人", "酒仙",
                   "暗影恶魔", "独行德鲁伊", "混沌骑士", "米波", "娜迦海妖", "维萨吉", "美杜莎", "巨魔战将",
                   "伐木机", "钢背兽", "亚巴顿", "天涯墨客", "电炎绝手", "獸", "凯", "朗戈"}
        res = []
        for h in new.games:
            if h not in old.games or nm[h] not in patched:
                continue
            gn, go = new.games[h], old.games[h]
            if gn < 5000 or go < 1000:
                continue
            pn, po = sigmoid(new.base[h]), sigmoid(old.base[h])
            se = math.sqrt(pn * (1 - pn) / gn + po * (1 - po) / go) * 100
            res.append(((pn - po) * 100 / se, (pn - po) * 100, se, h, pn, po, gn))
        res.sort()
        for z, d, se, h, pn, po, gn in [r for r in res if abs(r[0]) > 2]:
            print(f"  {nm[h]:<10} {po * 100:5.1f} → {pn * 100:5.1f}  {d:+.1f}±{1.96 * se:.1f}  ({gn} 局)")

    if base_st:
        base = Model(base_st)
        print(f"\n== 相对 7.41f（{base.stats['matches']} 局）：自身胜率变化 / 整体克制变化 / 排名 ==")
        ids = [h for h in new.games if h in base.games and new.games[h] >= 2000 and base.games[h] >= 2000]
        d_ = sorted(((sigmoid(new.base[h]) - sigmoid(base.base[h])) * 100, h) for h in ids)
        print("  跌最多：")
        for d, h in d_[:10]:
            print(f"    {nm[h]:<10} {d:+5.1f}")
        print("  涨最多：")
        for d, h in d_[::-1][:10]:
            print(f"    {nm[h]:<10} {d:+5.1f}")
        agg = heroes_delta(new, base, 2000, 2000)
        agg.sort()
        print("  整体克制变弱：")
        for z, m, se, dp, h, n in [r for r in agg if r[0] < -2][:8]:
            print(f"    {nm[h]:<10} {m:+5.2f}±{1.96 * se:.2f} 点 (z={z:+.1f})")
        print("  整体克制变强：")
        for z, m, se, dp, h, n in [r for r in agg if r[0] > 2][::-1][:8]:
            print(f"    {nm[h]:<10} {m:+5.2f}±{1.96 * se:.2f} 点 (z={z:+.1f})")

    print("\n== 当前最强克制对位（对位局 ≥6000，正 = 前者克后者，近似百分点）==")
    rows = []
    for (a, b), (g, _) in new._vs.items():
        if a >= b or g < 6000:
            continue
        v, gn, _ = new.adv(a, b)
        rows.append((pct(v), a, b, gn))
    rows.sort()
    for v, a, b, gn in rows[::-1][:12]:
        print(f"  {nm[a]:<9} 克 {nm[b]:<9} {v:+5.1f}  ({gn} 局)")
    print("  反过来（前者被后者克）：")
    for v, a, b, gn in rows[:10]:
        print(f"  {nm[a]:<9} 被 {nm[b]:<9} 克  {v:+5.1f}  ({gn} 局)")


if __name__ == "__main__":
    main()
