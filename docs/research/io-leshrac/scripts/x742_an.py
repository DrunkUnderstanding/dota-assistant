"""精灵老鹿 7.42 玩法分布与胜率（2026-12-10，接 x742_fetch.py）。
口径：7.42 上线后（2026-11-18 21:28 UTC）超凡～冠绝天梯、两人同队、≥15 分钟。
玩法 = 谁打几号位 + 拉席克 / 艾欧的前两件大件路线。胜率 = 走这条路的人赢的比例，± 是 95% 区间。
    python -X utf8 docs/research/io-leshrac/scripts/x742_an.py
"""
import datetime as dt
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
import x742_fetch as source  # noqa: E402
from dota_assistant import kb  # noqa: E402
from dota_assistant.core.config import DATA_DIR  # noqa: E402

IO, LESH = source.IO, source.LESH
BIG = 1800                 # 大件门槛（金），和 hero-builds 一致
BIG_IO = 1500              # 艾欧是 5 号位，门槛放低一点（微光披风 / 精神护符这类）
MIN_N = 30                 # 至少多少局才列
RECENT_DAYS = 7


class Items:
    def __init__(self):
        self.base = kb.KnowledgeBase.load()
        self.od = json.loads((DATA_DIR / "opendota_items.json").read_text(encoding="utf-8"))
        self.key_of = {v["id"]: k for k, v in self.od.items() if isinstance(v, dict) and v.get("id")}

    def name(self, k):
        e = self.base.items.get(k)
        return e.name if e else (self.od.get(k) or {}).get("dname", k)

    def cost(self, k):
        e = self.base.items.get(k)
        return e.cost if e else ((self.od.get(k) or {}).get("cost") or 0)

    def boots(self, k):
        return "boots" in k


def load():
    """两张表都用同一批十人已解析、有位置和每分钟经济的对局。"""
    if not source.F.exists():
        raise SystemExit("请先运行 x742_fetch.py 生成 fetched2.jsonl（含每分钟经济）")
    ms = []
    for line in source.F.read_text(encoding="utf-8").splitlines():
        m = json.loads(line)
        if m.get("missing") or not source.PATCH_START <= (m.get("start") or 0) < source.END:
            continue
        ps = m["players"]
        if len(ps) != 10 or not all(p["parsed"] and p["pos"] and p.get("nw") for p in ps):
            continue
        pair = [p for p in ps if p["h"] in (IO, LESH)]
        if len(pair) != 2 or pair[0]["rad"] != pair[1]["rad"]:
            continue
        ms.append(m)
    if not ms:
        raise SystemExit("fetched2.jsonl 没有符合条件的对局，请检查抓取结果")
    return ms


def wilson(k, n):
    if not n:
        return 0, 0
    z = 1.96
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - r) * 100, (c + r) * 100


def big_route(p, it, th):
    """前两件大件（按第一次购买顺序，去掉鞋和消耗品）"""
    first, out = set(), []
    for t, iid in sorted(p["items"]):
        k = it.key_of.get(iid)
        if not k or k in first:
            continue
        first.add(k)
        if it.boots(k) or it.cost(k) < th:
            continue
        out.append((k, t))
        if len(out) == 2:
            break
    return out


def table(rows, label, min_n=MIN_N):
    print(f"\n## {label}")
    print(f"{'玩法':<34}{'局数':>6}{'占比':>8}{'胜率':>9}{'±95':>14}")
    tot = sum(r[1] for r in rows)
    for name, n, w in sorted(rows, key=lambda r: -r[1]):
        if n < min_n:
            continue
        lo, hi = wilson(w, n)
        print(f"{name:<34}{n:>6}{n / tot * 100:>7.1f}%{w / n * 100:>8.1f}%"
              f"{lo:>7.1f}~{hi:>-6.1f}")


def main():
    ms = load()
    it = Items()
    print(f"== 样本 {len(ms)} 局 ==")
    starts = [m["start"] for m in ms if m.get("start")]
    lo, hi = min(starts), max(starts)
    fmt = lambda t: dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%d %H:%M")
    print(f"时间范围 {fmt(lo)} ~ {fmt(hi)}（UTC）")
    win = sum(1 for m in ms if next(p["win"] for p in m["players"] if p["h"] == LESH))
    print(f"整体胜率 {win / len(ms) * 100:.1f}%（{win}/{len(ms)}）")

    # 位置组合
    pos = defaultdict(lambda: [0, 0])
    for m in ms:
        li = next(p for p in m["players"] if p["h"] == LESH)
        io = next(p for p in m["players"] if p["h"] == IO)
        key = (li["pos"], io["pos"])
        pos[key][0] += 1
        pos[key][1] += bool(li["win"])
    posname = lambda x: str(x).replace("POSITION_", "")
    table([(f"拉席克 {posname(a)} 号 + 艾欧 {posname(b)} 号", n, w) for (a, b), (n, w) in pos.items()], "位置组合")

    # 出装路线（各自前两件大件）
    for hid, th, who in ((LESH, BIG, "拉席克"), (IO, BIG_IO, "艾欧")):
        routes = defaultdict(lambda: [0, 0])
        for m in ms:
            p = next(x for x in m["players"] if x["h"] == hid)
            r = big_route(p, it, th)
            key = " → ".join(it.name(k) for k, _ in r) or "（无大件）"
            routes[key][0] += 1
            routes[key][1] += bool(p["win"])
        table([(k, n, w) for k, (n, w) in routes.items()], f"{who} 前两件大件（≥{th} 金，不算鞋）")

    # 最近的局：同样的路线在最近 RECENT_DAYS 天还有多少
    hi_t = max(m["start"] for m in ms)
    recent = [m for m in ms if m.get("start") and m["start"] > hi_t - RECENT_DAYS * 86400]
    print(f"\n最近 {RECENT_DAYS} 天（{len(recent)} 局）里各位置组合：")
    rp = Counter()
    for m in recent:
        li = next(p for p in m["players"] if p["h"] == LESH)
        io = next(p for p in m["players"] if p["h"] == IO)
        rp[(li["pos"], io["pos"])] += 1
    for k, n in rp.most_common():
        print(f"  拉席克 {posname(k[0])} 号 + 艾欧 {posname(k[1])} 号：{n} 局")
    # 中位时长
    durs = statistics.median(m["dur"] for m in ms)
    print(f"\n中位时长 {durs / 60:.1f} 分钟")


if __name__ == "__main__":
    main()
