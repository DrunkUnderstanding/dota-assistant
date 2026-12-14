"""克制 / 配合统计（OpenDota explorer）、英雄分位置场次 / 胜率（STRATZ，或没 token 时 OpenDota 分路凑的）：拉取、缓存路径、读取。"""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from pathlib import Path

from ..core.config import DATA_DIR, Config
from . import http

IDS_PER_DAY = 1_550_000   # match_id 每天大约增长这么多（2026-10 实测）
CHUNK_IDS = 1_000_000     # 单次 explorer 查询的 match_id 跨度（约 30 万局，6~9 秒）；超时会自动对半拆
MIN_DURATION = 15 * 60    # 少于 15 分钟的局多半是掉线 / 秒退，不计
WEEK = 7 * 86400          # STRATZ 按周分桶：周 = 从 1970-01-01（星期四）起每 7 天，`week` 参数传那周开始的 unix 时间


# ---------- 当前版本上线时间（玩家 2026-11-19 定：版本更新以后的胜率只用更新以后的数据） ----------

VALVE_PATCHES = "https://www.dota2.com/datafeed/patchnoteslist"
STEAM_NEWS = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"


def patch_start(log=http._say) -> tuple[str, int] | None:
    """完整版本号和统计起点（unix 秒）。OpenDota 通常只列大版本，不能单独用来判定当前版本。"""
    try:
        vp = http._get(VALVE_PATCHES, language="schinese")["patches"]
        cur = max(vp, key=lambda p: _patch_key(str(p["patch_number"])))
        name, day = str(cur["patch_number"]), int(cur["patch_timestamp"])
    except (*http.NETWORK_ERRORS, KeyError, ValueError, TypeError) as e:
        log(f"  Valve 更新日志没拉到（{e}）")
        return None
    if not _patch_key(name)[1]:   # OpenDota 没有字母补丁的时间，不为它占用限额
        try:
            od = http._get(f"{http.OPENDOTA}/constants/patch")
            last = max(od, key=lambda p: _patch_key(str(p["name"])))
            if _patch_key(str(last["name"])) > _patch_key(name):
                return None  # Valve 版本表滞后，不能继续统计上一版
            if last["name"] == name:
                return name, max(day, int(_iso_ts(last["date"])))
        except (*http.NETWORK_ERRORS, KeyError, ValueError, TypeError) as e:
            log(f"  OpenDota 版本表没拉到（{e}）")
    # Valve 的 patch_timestamp 只精确到日。字母补丁用官方 Steam 公告的发布时间，不能从当天零点算。
    try:
        news = http._get(STEAM_NEWS, appid=570, count=30, maxlength=80, feeds="steam_community_announcements")
        for item in news["appnews"]["newsitems"]:
            if re.search(rf"\b{re.escape(name)}\b", item["title"], re.I):
                return name, max(day, int(item["date"]))
    except (*http.NETWORK_ERRORS, KeyError, ValueError, TypeError) as e:
        log(f"  Steam 公告没拉到（{e}）")
    log(f"  {name} 只有更新日期，跳过更新当天的对局")
    return name, day + 86400


def _iso_ts(s: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def _patch_key(name: str) -> tuple:
    """'7.41f' → (7, 41, 'f')，比大小用"""
    head = name.rstrip("abcdefghijklmnopqrstuvwxyz")
    nums = tuple(int(x) for x in head.split(".") if x.isdigit())
    return nums, name[len(head):]


def known_patch() -> tuple[str, int] | None:
    """最后一次联网确认的补丁。即使后续下载失败，也能拒绝其他版本的缓存。"""
    path = DATA_DIR / "current_patch.json"
    if not path.exists():
        return None
    info = json.loads(path.read_text(encoding="utf-8"))
    return info["patch"], info["start"]


def require_patch(log=http._say) -> tuple[str, int]:
    patch = patch_start(log)
    if not patch:
        raise http.APIError("无法确认当前完整版本，暂停刷新胜率")
    previous = known_patch()
    if previous and _patch_key(patch[0]) < _patch_key(previous[0]):
        raise http.APIError(f"版本表落后于本机已确认的 {previous[0]}，暂停刷新胜率")
    if patch != previous:
        DATA_DIR.mkdir(exist_ok=True)
        path = DATA_DIR / "current_patch.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"patch": patch[0], "start": patch[1]}), encoding="utf-8")
        tmp.replace(path)
    return patch


def matches_patch(raw: dict, patch: tuple[str, int]) -> bool:
    """核对版本和实际样本下界，旧版未标时间的统计不能证明没有混入上一版。"""
    start = raw.get("sample_start") or raw.get("week") or raw.get("since")
    return raw.get("patch") == patch[0] and bool(start and start >= patch[1])


def stratz_week(patch: tuple[str, int], now: float | None = None) -> int | bool:
    """显式请求当前周。周中刚换版本时分位置改按天 / 小时凑，对线先不显示。"""
    cur = int((time.time() if now is None else now) // WEEK * WEEK)
    return cur if patch[1] <= cur else False


# ---------- 克制 / 配合 ----------

def _bracket_sql(cfg: Config) -> str:
    lo = cfg.rank_min * 10 if cfg.rank_min else 0
    hi = cfg.rank_max * 10 + 9 if cfg.rank_max else 99
    return f"AND avg_rank_tier BETWEEN {lo} AND {hi}" if (lo or hi != 99) else ""


def _chunk_queries(lo_id: int, hi_id: int, bracket: str, since: int) -> tuple[str, str]:
    base = (f"SELECT radiant_team r, dire_team d, radiant_win w FROM public_matches "
            f"WHERE match_id > {lo_id} AND match_id <= {hi_id} AND start_time >= {since} AND game_mode = 22 AND lobby_type = 7 "
            f"AND duration >= {MIN_DURATION} AND NOT (0 = ANY(radiant_team)) AND NOT (0 = ANY(dire_team)) "
            f"{bracket}")
    vs = (f"WITH m AS ({base}) SELECT a.h a, b.h b, count(*) g, "
          f"sum(CASE WHEN w THEN 1 ELSE 0 END) wa FROM m, unnest(m.r) a(h), unnest(m.d) b(h) GROUP BY 1, 2")
    # 同队两两组合：天辉一侧按天辉胜计，夜魇一侧按夜魇胜计
    syn = (f"WITH m AS ({base}) "
           f"SELECT a.h a, b.h b, count(*) g, sum(CASE WHEN w THEN 1 ELSE 0 END) wa "
           f"FROM m, unnest(m.r) a(h), unnest(m.r) b(h) WHERE a.h < b.h GROUP BY 1, 2 "
           f"UNION ALL "
           f"SELECT a.h a, b.h b, count(*) g, sum(CASE WHEN w THEN 0 ELSE 1 END) wa "
           f"FROM m, unnest(m.d) a(h), unnest(m.d) b(h) WHERE a.h < b.h GROUP BY 1, 2")
    return vs, syn


def fetch_stats(cfg: Config, log=http._say, *, patch: tuple[str, int]) -> dict:
    """天数和完整补丁取交集。match_id 只用来分块，所有分块都用对局开始时间过滤。"""
    latest = max(m["match_id"] for m in http._get(f"{http.OPENDOTA}/publicMatches"))
    start = latest - cfg.days * IDS_PER_DAY
    since = max(patch[1], int(time.time()) - cfg.days * 86400)
    if since == patch[1]:
        # 上线后第一局的 match_id（explorer 一次 min，平时约 2 秒）；IDS_PER_DAY 只是估算，多往前留一天
        try:
            rows = http._sql(f"SELECT min(match_id) m FROM public_matches "
                             f"WHERE match_id > {latest - (cfg.days + 1) * IDS_PER_DAY} AND start_time >= {since}")
            first = int(rows[0]["m"]) if rows and rows[0].get("m") else latest
        except http.NETWORK_ERRORS as e:
            # 2026-11-20 实测 explorer 忙时这条 min 会 Query read timeout，整次更新失败、推荐一直用旧版本的克制数据。
            # 退回按上线时长估算起点、多往前留一天：分块查询本身按 start_time 精确切，起点早一点只是多扫一两块
            ago = (time.time() - since) / 86400
            first = latest - int((ago + 1) * IDS_PER_DAY)
            log(f"  上线后第一局没查到（{e}），按上线时长估算起点")
        start = max(start, first - 1)
        log(f"  {patch[0]} 上线不到 {cfg.days} 天，只统计上线以后的局")
    # 活动期间一天能增长近 300 万个编号。按索引抽查估算起点，必要时向前扩，避免 14 天只拉到 9 天。
    try:
        while start > 0:
            rows = http._sql(f"SELECT start_time FROM public_matches WHERE match_id <= {start} "
                             "ORDER BY match_id DESC LIMIT 1")
            if not rows or int(rows[0]["start_time"]) < since:
                break
            start -= max(CHUNK_IDS, int((int(rows[0]["start_time"]) - since) / 86400 * IDS_PER_DAY))
    except http.NETWORK_ERRORS as e:
        log(f"  核对编号范围失败（{e}），按估算范围统计")
    bracket = _bracket_sql(cfg)

    vs = defaultdict(lambda: [0, 0])    # (a,b) -> [a 打 b 的局数, a 赢的局数]
    syn = defaultdict(lambda: [0, 0])   # (a,b) a<b -> [同队局数, 赢的局数]
    total = 0

    def run(lo: int, hi: int) -> None:
        nonlocal total
        q_vs, q_syn = _chunk_queries(lo, hi, bracket, since)
        try:
            rows_vs, rows_syn = http._sql(q_vs), http._sql(q_syn)
        except RuntimeError:
            if hi - lo <= CHUNK_IDS // 8:
                raise
            mid = (lo + hi) // 2
            run(lo, mid)
            run(mid, hi)
            return
        for r in rows_vs:
            g, wa = int(r["g"]), int(r["wa"])
            # 行是「天辉 a 对夜魇 b」，两个视角都记上
            vs[(r["a"], r["b"])][0] += g
            vs[(r["a"], r["b"])][1] += wa
            vs[(r["b"], r["a"])][0] += g
            vs[(r["b"], r["a"])][1] += g - wa
            total += g
        for r in rows_syn:
            syn[(r["a"], r["b"])][0] += int(r["g"])
            syn[(r["a"], r["b"])][1] += int(r["wa"])
        log(f"  match_id {lo}..{hi} 完成，累计 {total // 25} 局")

    for lo in range(start, latest, CHUNK_IDS):
        run(lo, min(lo + CHUNK_IDS, latest))
    matches = total

    return {
        "fetched_at": int(time.time()),
        "lo_id": start,          # 统计用到的 match_id 范围；回测只用 hi_id 之后的对局，避免拿考题当答案
        "hi_id": latest,
        "days": cfg.days,
        "since": since if since == patch[1] else None,  # 展示「上线以来」还是「最近 N 天」
        "sample_start": since,
        "patch": patch[0],
        "rank_min": cfg.rank_min,
        "rank_max": cfg.rank_max,
        "matches": matches // 25,
        "vs": [[a, b, g, w] for (a, b), (g, w) in vs.items()],
        "syn": [[a, b, g, w] for (a, b), (g, w) in syn.items()],
    }


def stats_path(cfg: Config) -> Path:
    return DATA_DIR / f"stats_r{cfg.rank_min}-{cfg.rank_max}_d{cfg.days}.json"

# ---------- 英雄分位置数据（STRATZ） ----------

_POSITIONS = ("1", "2", "3", "4", "5")
# 分位置胜率只算打到第几分钟还没结束的局。玩家 2026-10-26 定 30：速推局（一号位拉席克 35 分钟内结束的赢 72%）不算，
# 回测区分度 0.0666（全部局 0.0673、≥25 分钟 0.0676、≥35 分钟 0.0651），在噪声内。见 HANDOFF 第 29 节
POSITION_MIN_MINUTES = 30


def fetch_positions(cfg: Config, patch: tuple[str, int], log=http._say) -> dict:
    """{英雄 id: {位置 1~5: [局数, 胜场]}}，STRATZ 对应段位、只算打到 POSITION_MIN_MINUTES 分钟的局。
    STRATZ 不分时间的 stats 给的是「打到 maxTime 分钟还没结束」的局数 / 胜场，maxTime 不写默认 35（2026-10-26 实测），
    写 0 是全部对局。只用当前版本的时间桶（见 stratz_week）"""
    week = stratz_week(patch)
    if week is False:
        return _positions_since(cfg, patch, log)
    q = """query($b: [RankBracketBasicEnum], $mx: Int, $w: Long) { heroStats { stats(bracketBasicIds: $b, groupByPosition: true,
             maxTime: $mx, week: $w) { heroId position matchCount winCount } } }"""
    out: dict[str, dict[str, list[int]]] = defaultdict(dict)
    for r in http._stratz(cfg, q, b=http._stratz_brackets(cfg), mx=POSITION_MIN_MINUTES, w=week)["heroStats"]["stats"]:
        pos = (r["position"] or "").removeprefix("POSITION_")
        if pos in _POSITIONS:
            out[str(r["heroId"])][pos] = [r["matchCount"], r["winCount"]]
    return {"fetched_at": int(time.time()), "brackets": http._stratz_brackets(cfg), "min_minutes": POSITION_MIN_MINUTES,
            "week": week, "patch": patch[0], "heroes": out}


def _positions_since(cfg: Config, patch: tuple[str, int], log=http._say) -> dict:
    """版本是这周中间上的：STRATZ 按天（winDay，晚一天才有）+ 按小时（winHour，只有最近约 30 小时）凑上线以后的分位置场次。
    这两个接口不能按时长筛，所以这份不只算打到 30 分钟的局（min_minutes 记 0）"""
    log(f"  {patch[0]} 是这周中间上的，按天 / 按小时凑上线以后的分位置数据")
    br = [b for basic in http._stratz_brackets(cfg) if basic != "ALL" for b in basic.split("_")]
    q = """query($b: [RankBracket], $p: [MatchPlayerPositionType]) { heroStats {
             d: winDay(take: 8, bracketIds: $b, positionIds: $p, groupBy: HERO_ID) { day heroId matchCount winCount }
             h: winHour(take: 48, bracketIds: $b, positionIds: $p, groupBy: HERO_ID) { hour heroId matchCount winCount } } }"""
    out: dict[str, dict[str, list[int]]] = defaultdict(dict)
    for pos in _POSITIONS:
        res = http._stratz(cfg, q, b=br or None, p=[f"POSITION_{pos}"])["heroStats"]
        days = [r for r in res["d"] or [] if r["day"] >= patch[1]]
        covered = {r["day"] for r in days}
        hours = [r for r in res["h"] or [] if r["hour"] >= patch[1] and r["hour"] // 86400 * 86400 not in covered]
        for r in days + hours:
            gw = out[str(r["heroId"])].setdefault(pos, [0, 0])
            gw[0] += r["matchCount"]
            gw[1] += r["winCount"]
    return {"fetched_at": int(time.time()), "brackets": http._stratz_brackets(cfg), "min_minutes": 0,
            "since": patch[1], "patch": patch[0], "heroes": out}


def positions_path(cfg: Config) -> Path:
    return DATA_DIR / f"positions_r{cfg.rank_min}-{cfg.rank_max}.json"


# 没填 STRATZ token 时用 OpenDota 分路数据凑的分位置数据（怎么凑见 fetch_positions_opendota）
OPENDOTA_POSITIONS = DATA_DIR / "positions_opendota.json"


def _current_cache(path: Path) -> dict | None:
    if not path.exists():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    patch = known_patch()
    return raw if patch and matches_patch(raw, patch) else None


def positions_source(cfg: Config) -> str | None:
    """分位置数据从哪来：'stratz' / 'opendota'（没 token 时凑的）/ None（都没有，推荐按定位标签粗筛位置）"""
    return "stratz" if _current_cache(positions_path(cfg)) else "opendota" if OPENDOTA_POSITIONS.exists() else None


def load_positions(cfg: Config) -> dict[int, dict[int, tuple[int, int]]] | None:
    """有 STRATZ 的（填过 token，或打包版自带的）用它，没有再用 OpenDota 凑的"""
    data = _current_cache(positions_path(cfg))
    if not data:
        if not OPENDOTA_POSITIONS.exists():
            return None
        data = json.loads(OPENDOTA_POSITIONS.read_text(encoding="utf-8"))
    raw = data["heroes"]
    return {int(h): {int(pos): tuple(gw) for pos, gw in v.items()} for h, v in raw.items()}


# 对线胜负（STRATZ laneOutcome，2026-11-09 参考同行 gg-go-next 的「对线模式」）：英雄打某个位置时，对上某个英雄那条线的赢 / 平 / 输。
# 一次 GraphQL 用别名查 LANE_BATCH 个英雄（实测 20 个约 1 秒），5 个位置 × 7 次 ≈ 35 次请求
LANE_BATCH = 20


def fetch_lanes(cfg: Config, hero_ids: list[int], log=http._say, *, patch: tuple[str, int]) -> dict | None:
    """{位置: {英雄: {对线英雄: [线数, 赢线 − 输线]}}}（赢 / 输都含碾压；对线英雄不分他打几号位），STRATZ 对应段位最近的天梯。
    和分位置一样按 stratz_week 挑周；版本是这周中间上的（laneOutcome 只能按周取）返回 None：先不显示对线，不拿旧版本的凑"""
    week = stratz_week(patch)
    if week is False:
        return None
    br = http._stratz_brackets(cfg)
    fields = "heroId2 matchCount winCount lossCount stompWinCount stompLossCount"
    out: dict[str, dict[str, dict[str, list[int]]]] = {}
    for pos in _POSITIONS:
        rows: dict[str, dict[str, list[int]]] = {}
        for i in range(0, len(hero_ids), LANE_BATCH):
            chunk = hero_ids[i:i + LANE_BATCH]
            q = ("query($p: [MatchPlayerPositionType], $b: [RankBracketBasicEnum], $w: Long) { heroStats { "
                 + " ".join(f"h{h}: laneOutcome(heroId: {h}, isWith: false, week: $w, positionIds: $p, bracketBasicIds: $b) "
                            f"{{ {fields} }}" for h in chunk) + " } }")
            for alias, rs in http._stratz(cfg, q, p=[f"POSITION_{pos}"], b=br, w=week)["heroStats"].items():
                rows[alias[1:]] = {str(r["heroId2"]): [r["matchCount"], r["winCount"] + r["stompWinCount"]
                                                       - r["lossCount"] - r["stompLossCount"]] for r in rs or []}
        out[pos] = rows
        log(f"  {pos} 号位：{len(rows)} 个英雄，{sum(v[0] for r in rows.values() for v in r.values())} 条对位记录")
    return {"fetched_at": int(time.time()), "brackets": br, "week": week, "patch": patch[0],
            "positions": out}


def lanes_path(cfg: Config) -> Path:
    return DATA_DIR / f"lanes_r{cfg.rank_min}-{cfg.rank_max}.json"


def load_lanes(cfg: Config) -> dict[int, dict[int, dict[int, tuple[int, int]]]] | None:
    """{位置: {英雄: {对线英雄: (线数, 赢线 − 输线)}}}；没拉过（没 token / 还没 update）返回 None"""
    data = _current_cache(lanes_path(cfg))
    if not data:
        return None
    raw = data["positions"]
    return {int(pos): {int(h): {int(e): tuple(v) for e, v in row.items()} for h, row in heroes.items()}
            for pos, heroes in raw.items()}


def load_stats(cfg: Config) -> dict:
    p = stats_path(cfg)
    data = _current_cache(p)
    if not data:
        raise FileNotFoundError(f"没有当前版本的统计 {p.name}，先运行：python -m dota_assistant update")
    return data
