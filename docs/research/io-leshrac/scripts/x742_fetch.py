"""精灵老鹿 7.42 全量抓取（2026-12-10，玩家问「最新版本这个组合不同玩法的胜率」）。
OpenDota explorer 取 7.42 上线后超凡～冠绝天梯、两人同队的全部对局编号，STRATZ 抓位置 / 出装 / 输赢。
可续：含每分钟经济的记录统一存到 data/research/io-742/fetched2.jsonl。"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from dota_assistant.core import config  # noqa: E402
from dota_assistant.core.config import DATA_DIR  # noqa: E402
from dota_assistant.sources import http  # noqa: E402

IO, LESH = 91, 52
PATCH_START = 1795037287       # 7.42 上线 2026-11-18 21:28 UTC
END = int(datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp())  # 固定研究窗口，重抓时不混入后续版本
OUT = DATA_DIR / "research" / "io-742"
IDS = OUT / "ids.json"
F = OUT / "fetched2.jsonl"


def match_ids():
    if IDS.exists():
        return json.loads(IDS.read_text(encoding="utf-8"))
    ids = http._sql(
        "SELECT match_id FROM public_matches "
        f"WHERE match_id > 9095000000 AND start_time >= {PATCH_START} AND start_time < {END} "
        "AND game_mode = 22 AND lobby_type = 7 AND duration >= 900 "
        "AND avg_rank_tier BETWEEN 70 AND 89 "
        f"AND (({IO} = ANY(radiant_team) AND {LESH} = ANY(radiant_team)) "
        f"     OR ({IO} = ANY(dire_team) AND {LESH} = ANY(dire_team)))")
    ids = sorted(r["match_id"] for r in ids)
    IDS.write_text(json.dumps(ids), encoding="utf-8")
    return ids

FIELDS = ("id startDateTime didRadiantWin durationSeconds "
          "players { heroId isRadiant position isVictory "
          "stats { networthPerMinute itemPurchases { time itemId } } }")


def compact(m):
    ps = []
    for p in m["players"]:
        s = p.get("stats") or {}
        ps.append({"h": p["heroId"], "rad": p["isRadiant"], "pos": p.get("position"),
                   "win": p["isVictory"],
                   "items": [(x["time"], x["itemId"]) for x in s.get("itemPurchases") or []],
                   "nw": s.get("networthPerMinute"),
                   "parsed": s.get("itemPurchases") is not None})
    return {"id": m["id"], "start": m.get("startDateTime"), "win_rad": m["didRadiantWin"],
            "dur": m["durationSeconds"], "players": ps}


def fetch(cfg, todo, f):
    for k in range(0, len(todo), 20):
        chunk = todo[k:k + 20]
        q = "{ " + " ".join(f"m{j}: match(id: {mid}) {{ {FIELDS} }}" for j, mid in enumerate(chunk)) + " }"
        for _ in range(30):
            try:
                res = http._stratz(cfg, q)
                break
            except Exception as e:  # noqa: BLE001
                print(f"出错 {str(e)[:80]}，20 秒后重试", flush=True)
                time.sleep(20)
        else:
            raise SystemExit("重试次数已用完，请稍后重新运行以续抓")
        for j, mid in enumerate(chunk):
            m = res.get(f"m{j}")
            f.write(json.dumps(compact(m) if m else {"id": mid, "missing": True}) + "\n")
        f.flush()
        if (k // 20) % 20 == 0:
            print(k + len(chunk), "/", len(todo), flush=True)
        time.sleep(0.45)        # 免费 token 每分钟 150 次


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ids = match_ids()
    done = set()
    if F.exists():
        with F.open(encoding="utf-8") as f:
            done = {json.loads(line)["id"] for line in f}
    todo = [i for i in ids if i not in done]
    print("两人同队", len(ids), "局，已取", len(ids) - len(todo), "还要", len(todo), flush=True)
    if todo:
        with F.open("a", encoding="utf-8") as f:
            fetch(config.load(), todo, f)
    print("done", flush=True)


if __name__ == "__main__":
    main()
