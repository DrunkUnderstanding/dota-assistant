"""赛后解说页只读已有记录，按比赛整理可选时间点，不把 GSI 原文发给页面。"""
from __future__ import annotations

import json
from pathlib import Path

from ..domain import death, lanelog


def matches(lanes: Path, deaths: Path) -> list[dict]:
    games = {}

    def add(match, clock, title, date, hero=None):
        key = str(match or "")
        # 本地 / 机器人局的编号跨启动会复用，不能据此拼成一局。
        if not key.isdecimal() or not int(key) or type(clock) not in (float, int) or not -600 <= clock <= 86400:
            return
        game = games.setdefault(key, {"id": key, "date": date, "hero": "", "events": {}})
        if isinstance(hero, str) and hero:
            game["hero"] = hero
        game["events"][round(clock), title] = {"clock": round(clock), "title": title}

    if lanes.is_file():
        with lanes.open(encoding="utf-8", errors="replace") as src:
            for line in src:
                try:
                    row = json.loads(line)
                    hits = (row.get("player") or {}).get("last_hits")
                    title = f"对线 · {hits} 正补" if type(hits) is int else "对线复盘"
                    add(row["match"], row["clock"], title, str(row.get("at", ""))[:10], row.get("hero_name"))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue

    for file in sorted(deaths.glob("*.json"))[-50:]:
        try:
            pushes = json.loads(file.read_text(encoding="utf-8"))["pushes"]
            last = pushes[-1]
            count = last["player"]["deaths"]
            if type(count) is not int or count <= 0:
                continue
            # 复盘文件尾部可能已有多次死亡后的推送，取计数刚增加的那一帧。
            first = next(p for p in pushes if p.get("player", {}).get("deaths") == count)
            state = first["map"]
            date = file.stem[:8]
            add(state["matchid"], state["clock_time"], f"第 {count} 次死亡",
                f"{date[:4]}-{date[4:6]}-{date[6:]}")
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, StopIteration):
            continue

    result = sorted(games.values(), key=lambda g: (g["date"], int(g["id"])), reverse=True)[:50]
    for game in result:
        events = game["events"]
        game["events"] = [events[k] for k in sorted(events)]
    return result


def recent() -> list[dict]:
    return matches(lanelog.LOG_FILE, death.DUMP_DIR)
