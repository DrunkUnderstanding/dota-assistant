"""英雄克制查询网页：选一个英雄，看它克谁、被谁克（统计）和机制上为什么（官方原文）。

    python -X utf8 docs/research/hero-counters/scripts/build.py

输入：克制统计 data/stats_r7-8_d14.json（和助手选人推荐同一份，按当前版本上线时间切）、
知识库 data/kb/kb.json（Valve 官方技能原文）、英雄横图 data/portraits/<id>.png。
输出：data/mockups/<知识库版本>-英雄克制.html（单文件，头像内嵌，双击打开）。

统计口径和 domain.engine 完全一样：对位优势 = 对位胜率（K_VS 收缩）减去「按双方自身强度推算的期望」，logit 空间，
×25 换成近似百分点。机制理由只认几组硬对位，关键词从官方原文抽、每条附原句，查不到就写「没找到」，不编
（规则在 dota_assistant/domain/counters.py，和助手里的「英雄克制」页共用）。
"""
from __future__ import annotations

import base64
import io
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

from dota_assistant import kb  # noqa: E402
from dota_assistant.core.config import DATA_DIR  # noqa: E402
from dota_assistant.domain.counters import MIN_PAIR, tags_of, why  # noqa: E402
from dota_assistant.domain.engine import K_VS, logit, pct, sigmoid  # noqa: E402

PAGE = Path(__file__).resolve().parents[1] / "page.html"
STATS = DATA_DIR / "stats_r7-8_d14.json"
# 机制对位规则（RULES / tags_of / why）和对位局数下限 MIN_PAIR 在 dota_assistant/domain/counters.py：
# 2026-12-07 助手里加了「英雄克制」页，规则搬进产品代码，这里只管出单文件网页


# ---------------------------------------------------------------- 统计
def matchup_table(stats: dict):
    vs = {(a, b): (g, w) for a, b, g, w in stats["vs"]}
    games, wins = {}, {}
    for (a, _), (g, w) in vs.items():
        games[a] = games.get(a, 0) + g
        wins[a] = wins.get(a, 0) + w
    base = {h: logit((wins[h] + 50) / (games[h] + 100)) for h in games}
    return vs, base, {h: g // 5 for h, g in games.items()}


def portrait(hid: int) -> str:
    p = DATA_DIR / "portraits" / f"{hid}.png"
    if not p.exists():
        return ""
    im = Image.open(p).convert("RGB").resize((96, 54), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def main() -> None:
    kbase = kb.KnowledgeBase.load()
    if not kbase:
        sys.exit("还没有知识库：先 python -m dota_assistant kb update")
    stats = json.loads(STATS.read_text(encoding="utf-8"))
    heroes = json.loads((DATA_DIR / "heroes.json").read_text(encoding="utf-8"))
    vs, base, games = matchup_table(stats)

    ids = [h["id"] for h in heroes if h["id"] in kbase.heroes and games.get(h["id"], 0) >= 300]
    tags = {h: tags_of(kbase.heroes[h]) for h in ids}
    reasons, rid = [], {}            # 理由去重：同一句话只存一次

    def rref(r: dict) -> int:
        key = json.dumps(r, ensure_ascii=False, sort_keys=True)
        if key not in rid:
            rid[key] = len(reasons)
            reasons.append(r)
        return rid[key]

    rows = {}
    for h in ids:
        out = []
        for e in ids:
            if e == h:
                continue
            g, w = vs.get((h, e), (0, 0))
            if g < MIN_PAIR:
                continue
            expect = base[h] - base[e]
            p = w / g
            adv = logit((w + K_VS * sigmoid(expect)) / (g + K_VS)) - expect
            se = math.sqrt(p * (1 - p) / g)
            z = (p - sigmoid(expect)) / se if se else 0.0
            good = [rref(r) for r in why(kbase.heroes[h], kbase.heroes[e], tags[h], tags[e])]
            bad = [rref(r) for r in why(kbase.heroes[e], kbase.heroes[h], tags[e], tags[h])]
            out.append([e, round(pct(adv), 2), round(p * 100, 1), g, round(1.96 * se * 100, 1), round(z, 1), good, bad])
        rows[h] = out

    info = {h["id"]: h for h in heroes}
    data = {
        "patch": stats.get("patch"), "kb_patch": kbase.patch, "matches": stats["matches"],
        "rank": "超凡入圣～冠绝一世", "days": stats.get("days"), "min_pair": MIN_PAIR,
        "heroes": [{"id": h, "name": info[h]["name_cn"], "en": info[h]["name_en"], "attr": info[h].get("attr"),
                    "wr": round(sigmoid(base[h]) * 100, 1), "games": games[h], "img": portrait(h)} for h in ids],
        "rows": rows, "reasons": reasons,
    }
    html = PAGE.read_text(encoding="utf-8").replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    out = DATA_DIR / "mockups" / f"{kbase.patch}-英雄克制.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    n_pairs = sum(len(v) for v in rows.values())
    n_why = sum(1 for v in rows.values() for r in v if r[6])
    print(f"{len(ids)} 个英雄，{n_pairs} 个对位（≥{MIN_PAIR} 局），{n_why} 个有机制理由，理由 {len(reasons)} 条；"
          f"{out}（{out.stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()
