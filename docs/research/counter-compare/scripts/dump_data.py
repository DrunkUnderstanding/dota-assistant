# -*- coding: utf-8 -*-
"""导出对比数据给报告页用（复用 compare.py 的算法）"""
import importlib.util, json, math, sys
from pathlib import Path

ROOT = Path(r"d:/xqs/dota-assistant")
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("cmp", ROOT / "docs/research/counter-compare/compare.py")
cmp = importlib.util.module_from_spec(spec); spec.loader.exec_module(cmp)
from dota_assistant.domain.engine import sigmoid, pct

new = cmp.Model(cmp.load(ROOT / "data/stats_r7-8_d14.json"))
old_st = cmp.stats_from_zip(ROOT / "build/Dota选人助手-20261125-adf7c7d.zip")
base_st = cmp.stats_from_zip(ROOT / "build/dota-assistant-20261111-a6ff3e2.zip")
old, base = cmp.Model(old_st), cmp.Model(base_st)
nm = cmp.names()

out = {"datasets": [
    {"label": "7.41f（11-11）", "matches": base.stats["matches"], "patch": base.stats.get("patch")},
    {"label": "7.42 头两天（11-20）", "matches": old.stats["matches"], "patch": old.stats.get("patch")},
    {"label": "7.42 上线两周（12-02）", "matches": new.stats["matches"], "patch": new.stats.get("patch")},
]}

# A. 相对 7.41f 自身胜率变化
ids = [h for h in new.games if h in base.games and new.games[h] >= 2000 and base.games[h] >= 2000]
d_ = sorted(((sigmoid(new.base[h]) - sigmoid(base.base[h])) * 100, h) for h in ids)
out["own_vs_741f"] = [{"name": nm[h], "delta": round(d, 2)} for d, h in (d_[:12] + d_[::-1][:12])]

# B. 7.42a 改动英雄 头两天 vs 现在
PATCHED = {"主宰", "变体精灵", "幻影长矛手", "沙王", "斯温", "莉娜", "暗影萨满", "力丸", "兽王", "虚空假面",
           "冥魂大帝", "幻影刺客", "戴泽", "全能骑士", "哈斯卡", "育母蜘蛛", "矮人直升机", "狼人", "酒仙",
           "暗影恶魔", "独行德鲁伊", "混沌骑士", "米波", "娜迦海妖", "维萨吉", "美杜莎", "巨魔战将",
           "伐木机", "钢背兽", "亚巴顿", "天涯墨客", "电炎绝手", "獸", "凯", "朗戈"}
res = []
for h in new.games:
    if h not in old.games or nm[h] not in PATCHED: continue
    gn, go = new.games[h], old.games[h]
    if gn < 5000 or go < 1000: continue
    pn, po = sigmoid(new.base[h]), sigmoid(old.base[h])
    se = math.sqrt(pn*(1-pn)/gn + po*(1-po)/go) * 100
    res.append({"name": nm[h], "old": round(po*100, 1), "new": round(pn*100, 1),
                "delta": round((pn-po)*100, 1), "se": round(se, 2), "games": gn})
res.sort(key=lambda r: r["delta"])
out["vs_first_days"] = res

# C. 对位散点（11-20 -> 现在）
rows = cmp.pair_rows(new, old, 2000, 300)
pts = []
for d, se, an, ao, a, b, go, gn in rows:
    pts.append({"a": nm[a], "b": nm[b], "dx": round(pct(ao), 2), "dy": round(pct(an), 2),
                "d": round(d, 2), "se": round(se, 2), "go": go, "gn": gn,
                "sig": abs(d) > 2 * se})
out["pairs"] = pts
out["pairs_meta"] = {"n": len(pts), "sig2": sum(1 for p in pts if p["sig"]),
                     "sig3": sum(1 for p in pts if abs(p["d"]) > 3 * p["se"]),
                     "rand2": round(len(pts) * 0.05)}

# D. 当前最强克制
rows = []
for (a, b), (g, _) in new._vs.items():
    if a >= b or g < 6000: continue
    v, gn, _ = new.adv(a, b)
    rows.append((pct(v), a, b, gn))
rows.sort()
out["top_counters"] = [{"a": nm[a], "b": nm[b], "v": round(v, 1), "games": gn} for v, a, b, gn in rows[::-1][:12]]
out["bottom_counters"] = [{"a": nm[a], "b": nm[b], "v": round(v, 1), "games": gn} for v, a, b, gn in rows[:10]]

(ROOT / "tmp_cmp/data.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("ok", len(out["pairs"]), "pairs,", len(out["vs_first_days"]), "heroes")
