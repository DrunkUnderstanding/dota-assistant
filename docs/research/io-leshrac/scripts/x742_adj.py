"""精灵老鹿 7.42 玩法胜率 + 同局势校正（2026-12-10，接 x742_fetch.py 的 fetched2.jsonl）。
原始路线胜率基本都是「买得起说明领先」的偏差；这里按做完那件装备那一分钟两队经济差应有的胜率扣掉，
再减同位置组合中达到展示门槛的各路线平均偏差（路线等权）。
    python -X utf8 docs/research/io-leshrac/scripts/x742_adj.py
"""
import statistics
from collections import defaultdict

import x742_an as analysis

IO, LESH = analysis.IO, analysis.LESH
MIN_N = 40
KW, KCLIP = 1000, 15      # 经济差每 1000 金一档，±15 档封顶


def gold(m):
    """每分钟两队总经济：{分钟: (天辉, 夜魇)}"""
    out = {}
    for i in range(60):
        t = sum(p["nw"][i] for p in m["players"] if p["rad"] and i < len(p["nw"] or []))
        d = sum(p["nw"][i] for p in m["players"] if not p["rad"] and i < len(p["nw"] or []))
        if t or d:
            out[i + 1] = (t, d)      # 第 i 个是第 i+1 分钟（和 campStack 一样的口径）
    return out


def main():
    ms = analysis.load()
    it = analysis.Items()
    print(f"样本 {len(ms)} 局（10 人都解析、有位置、有每分钟经济）")
    uni = {m["id"]: gold(m) for m in ms}

    # 经济差 → 应有胜率曲线：分钟 5 分钟一档、经济差 1000 金一档
    buckets = defaultdict(lambda: [0, 0])
    for m in ms:
        r = next(x for x in m["players"] if x["h"] == LESH)
        for minute, (t, d) in uni[m["id"]].items():
            mb = int(round(minute / 5.0)) * 5
            diff = (t - d) if r["rad"] else (d - t)     # 都以拉席克这边为「我方」
            db = max(-KCLIP, min(KCLIP, int(round(diff / KW))))
            b = buckets[(mb, db)]
            b[0] += 1
            b[1] += bool(r["win"])
    bym = defaultdict(lambda: [0, 0])
    for (mb, db), (n, w) in buckets.items():
        bym[mb][0] += n
        bym[mb][1] += w
    exp_rate = {}
    for k, (n, w) in buckets.items():
        if n >= 200:
            exp_rate[k] = w / n
    for mb, (n, w) in bym.items():
        for db in range(-KCLIP, KCLIP + 1):
            exp_rate.setdefault((mb, db), w / n)     # 经济差档太稀就用分钟档

    def expect(m, p, t):
        g = uni[m["id"]].get(max(1, min(59, int(round(t / 60.0)))))
        if not g:
            return None
        diff = (g[0] - g[1]) if p["rad"] else (g[1] - g[0])
        mb = int(round(int(round(t / 60.0)) / 5.0)) * 5
        db = max(-KCLIP, min(KCLIP, int(round(diff / KW))))
        return exp_rate.get((mb, db), exp_rate.get((mb, 0)))

    # 位置组合限定：拉席克 1 + 艾欧 5
    def pos_of(m):
        li = next(p for p in m["players"] if p["h"] == LESH)
        io = next(p for p in m["players"] if p["h"] == IO)
        return (str(li["pos"]).replace("POSITION_", ""), str(io["pos"]).replace("POSITION_", ""))

    hi = max(m["start"] for m in ms)
    for hid, th, who in ((LESH, analysis.BIG, "拉席克"), (IO, analysis.BIG_IO, "艾欧")):
        rows = defaultdict(lambda: [0, 0, 0.0, 0.0, 0])   # n, win, sum(win-exp), sum(exp), n_recent
        for m in ms:
            if pos_of(m) != ("1", "5"):
                continue
            p = next(x for x in m["players"] if x["h"] == hid)
            bs = analysis.big_route(p, it, th)
            key = " → ".join(it.name(k) for k, _ in bs[:2]) or "（无大件）"
            w = bool(p["win"])
            tr = rows[key]
            tr[0] += 1
            tr[1] += w
            if bs:
                e = expect(m, p, bs[min(1, len(bs) - 1)][1])
                if e is not None:
                    tr[2] += w - e
                    tr[3] += e
            if m["start"] > hi - analysis.RECENT_DAYS * 86400:
                tr[4] += 1
        adj_all = [(v[2] / v[0]) for v in rows.values() if v[0] >= MIN_N]
        base = statistics.mean(adj_all) if adj_all else 0
        print(f"\n## {who}：前两件大件（≥{th} 金，不算鞋；只算拉席克 1 号 + 艾欧 5 号）")
        print(f"{'玩法':<30}{'局数':>6}{'近7天':>6}{'胜率':>8}{'±95':>13}{'同局势':>9}")
        for k, v in sorted(rows.items(), key=lambda kv: -kv[1][0]):
            if v[0] < MIN_N:
                continue
            l, h = analysis.wilson(v[1], v[0])
            adj = (v[2] / v[0] - base) * 100
            print(f"{k:<30}{v[0]:>6}{v[4]:>6}{v[1] / v[0] * 100:>7.1f}%"
                  f"{l:>7.1f}~{h:<6.1f}{adj:>+8.1f}")


if __name__ == "__main__":
    main()
