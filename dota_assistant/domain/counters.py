"""英雄克制与搭配查询：对手看克制和机制原文，队友看同队胜率与配合加成（web/counters.html）。

统计口径就是选人推荐那一套（`Engine.advantage`）：对位胜率向「按双方自身强度推算的期望」收缩（K_VS），再减去期望，
logit × 25 换成近似百分点；数据也是同一份（`sources.stats.load_stats`，只算当前版本上线以后的局）。
机制理由只认几组官方原文写得出的硬对位，关键词从原文抽、每条附双方原句，查不到就没有，不编（第 94 节研究脚本搬过来的）。

    Service(cfg).index()      英雄列表 + 数据说明
    Service(cfg).hero(id)     这个英雄的全部对位
    Service(cfg).pairs()      全部可比较的同队组合，每对只列一次
"""
from __future__ import annotations

import math
import re
import threading

from .. import kb
from ..core.config import Config
from ..sources import assets, player, stats as stats_mod
from .engine import MIN_GAMES, Engine, pct, sigmoid

MIN_PAIR = 500          # 对位局数低于这个不列（误差 > ±4 个百分点，没参考价值）

# ---------------------------------------------------------------- 机制对位
# 每条：(编号, 攻方标签, 守方标签, 说法)。说法里 {a} = 攻方技能、{v} = 守方英雄、{vab} = 守方技能。
# 前四条和 explain.py 的 GOOD 一致（选人推荐卡片上用的就是那几条）；后两条是克制查询加的。
# 破坏那条不写「失效」：有的被动只是不能叠新层（戴泽编织原文「破坏不会使现有叠加效果提供的加成失效」），以原句为准
RULES = (
    ("evasion", ("克敌机先", "无视闪避"), ("提供闪避",), "{a}无视闪避，{v}的{vab}闪避没用"),
    ("invis", ("反隐 / 显形",), ("隐身",), "{a}能显形，{v}的{vab}隐身藏不住"),
    ("break", ("施加破坏",), ("怕破坏",), "{a}能施加破坏，{v}的{vab}会被破坏压制"),
    ("pierce", ("无视技能免疫",), ("提供技能免疫",), "{a}无视技能免疫，{v}开{vab}也躲不掉"),
    ("multi", ("随单位数放大",), ("多单位",), "{a}的伤害随单位数放大，{v}的{vab}造出的单位越多挨得越狠"),
    ("heal", ("降低治疗",), ("治疗",), "{a}降低或封住生命恢复，{v}的{vab}回血收益被削"),
)
# 额外抽的两个标签（kb.TAGS 里没有）：只认原文里写明的说法
EXTRA = {
    # 打到一个单位会再打周围 / 死了会炸 / 在敌人之间跳：对面单位越多，伤害越多。
    # 「弹射一次」「只弹被标记的单位」不算；给友军加分裂（马格纳斯授予力量）也不算
    # 「死亡时爆炸」只认敌人死了炸（沙王腐尸毒「使他们死亡时发生剧烈爆炸」），术士魔童是自己的召唤物死了炸，不算
    "随单位数放大": (r"反射波|分裂攻击|分裂效果|分裂伤害|使[^。；]{0,4}死亡时[^。；]{0,8}爆炸|弹射|在敌人之间跳跃",
                  r"不会分裂|无法分裂|不能分裂|弹射一次|标记的单位|友军|友方|0次"),
    # 只认对敌人生效的：排除「额外单位 / 小兵 / 非英雄单位提供的治疗减少」这类说自己的句子
    "降低治疗": (r"无法恢复生命|(生命恢复|生命回复|治疗)[^。；]{0,8}(降低|减少)|(降低|减少)[^。；]{0,8}(生命恢复|生命回复|治疗)",
             r"额外单位|小兵|野怪|非英雄|自身|自己的|友方|友军"),
}
# 「降低治疗」的句子还得说的是敌人
HEAL_CUT_OK = re.compile(r"敌|目标|他们")
# 守方「治疗」只算给队友 / 自己回血的句子（kb 的「治疗」标签会命中「次级目标只有 0% 治疗」这类说明）
HEAL_OK = re.compile(r"(治疗|恢复[^。；]{0,4}生命|生命[^。；]{0,4}恢复)")
HEAL_WHO = re.compile(r"友|队友|自身|她附近|他附近|身边")
HEAL_BAD = re.compile(r"受到伤害|无法恢复|降低|减少|次级目标|0%|窃取")
# 守方「幻象 / 召唤」只算自己造出多个单位的句子
MANY = re.compile(r"(产生|制造|召唤|创造|复制)[^。；]{0,8}幻象|幻象[^。；]{0,4}(破碎|模仿)|召唤[^。；]{0,4}(\d|两|多|一群|数)")


def _sort(hits: list) -> list:
    """同一个标签有多句时，正文的排前面，神杖 / 魔晶的排后面"""
    return sorted(hits, key=lambda x: x[1] not in x[0].text and not any(x[1] in n for n in x[0].notes))


def tags_of(h: kb.HeroKB) -> dict[str, list[tuple[kb.Entry, str]]]:
    """标签 → [(技能, 原句)]，含 kb.TAGS 和这里的 EXTRA"""
    out: dict[str, list] = {}
    for ab, tag, sent in h.with_tag(*kb.TAGS):
        out.setdefault(tag, []).append((ab, sent))
    for ab in h.abilities:
        sentences = [x.strip() for x in re.split(r"(?<=[。！；\n])", ab.main_text()) if x.strip()]
        for tag, (pat, exclude) in EXTRA.items():
            for s in sentences:
                if re.search(pat, s) and not re.search(exclude, s):
                    out.setdefault(tag, []).append((ab, s))
                    break
    out["治疗"] = [(ab, s) for ab, s in out.get("治疗", [])
                 if HEAL_OK.search(s) and HEAL_WHO.search(s) and not HEAL_BAD.search(s)]
    out["降低治疗"] = [(ab, s) for ab, s in out.get("降低治疗", []) if HEAL_CUT_OK.search(s)]
    out["多单位"] = [(ab, s) for t in ("幻象", "召唤") for ab, s in out.get(t, []) if MANY.search(s)]
    return {t: _sort(v) for t, v in out.items() if v}


def label(ab: kb.Entry, sentence: str) -> str:
    """技能名；原句出自神杖 / 魔晶说明时注明，免得当成白板就有"""
    if ab.scepter and sentence in ab.scepter and sentence not in ab.text:
        return f"{ab.name}（神杖）"
    if ab.shard and sentence in ab.shard and sentence not in ab.text:
        return f"{ab.name}（魔晶）"
    return ab.name


def why(a: kb.HeroKB, v: kb.HeroKB, ta: dict, tv: dict) -> list[dict]:
    """a 在机制上压 v 的理由，每条 {k: 哪一组, t: 一句话, q: [[英雄, 技能, 官方原句], …]}"""
    out = []
    for key, my, their, say in RULES:
        m = next((x for t in my for x in ta.get(t, [])), None)
        t = next((x for tag in their for x in tv.get(tag, [])), None)
        if not (m and t):
            continue
        if key == "invis" and "不会被反隐" in t[1]:      # 斯拉克暗影之舞：原文写明显形对它没用
            continue
        out.append({"k": key, "t": say.format(a=label(*m), v=v.name, vab=label(*t)),
                    "q": [[a.name, label(*m), m[1]], [v.name, label(*t), t[1]]]})
    # 技能免疫躲控制：官方 immunity 字段明确「不无视技能免疫」的控制才算
    imm = next(iter(ta.get("提供技能免疫", [])), None)
    if imm:
        ctrl = [(ab, s) for ab, _, s in v.with_tag(*kb.CONTROL_TAGS) if ab.pierces_immunity is False]
        if ctrl:
            ab, s = ctrl[0]
            out.append({"k": "immune", "t": f"{label(*imm)}有技能免疫，能躲{v.name}的{label(ab, s)}",
                        "q": [[a.name, label(*imm), imm[1]], [v.name, label(ab, s), s]]})
    # 斩杀穿保命：官方原文写明「X 的斩杀还是能杀 / 无法被 Y 阻止」（斧王淘汰之刃 ↔ 薄葬、战斗专注、禽戏）。
    # 只认带「斩杀 / 致死」和「还是 / 无法被 / 无法阻止」的句子，泛泛提到对方名字的不算（方向读不出来）
    mine = [ab.name for ab in a.abilities if len(ab.name) >= 3]
    theirs = [ab.name for ab in v.abilities if len(ab.name) >= 3]
    seen = set()
    for who, abs_, other in ((v, v.abilities, mine), (a, a.abilities, theirs)):
        for ab in abs_:
            for sent in re.split(r"(?<=[。！；\n])", "\n".join([ab.text, *ab.notes])):
                sent = sent.strip()
                hit = next((n for n in other if n in sent), None)
                if not hit or not re.search(r"斩杀|致死", sent):
                    continue
                # 守方说明里：「无法阻止 / 还是能斩杀 + 攻方技能」；攻方说明里只认「无法被 + 守方技能 + 阻止」，
                # 反过来写在攻方身上的（暗影萨满禽戏「无法阻止斧王的淘汰之刃」）说的是守方压攻方，方向相反
                if who is v and not re.search(r"还是|无法阻止|无法被", sent):
                    continue
                if who is a and not re.search(r"无法被[^。；]{0,6}" + re.escape(hit), sent):
                    continue
                pair = (hit, ab.name) if who is v else (ab.name, hit)
                if pair in seen:
                    continue
                seen.add(pair)
                out.append({"k": "kill", "t": f"{pair[0]}的斩杀不受{v.name}的{pair[1]}保护",
                            "q": [[who.name, ab.name, sent]]})
    return out


# ---------------------------------------------------------------- 统计
def pair_row(eng: Engine, h: int, e: int) -> dict | None:
    """h 对上 e 这一个对位：优势（百分点，正 = h 克 e）、原始胜率、局数、95% 区间、和期望差几个标准误；局数不到 MIN_PAIR 返回 None"""
    g, w = eng._vs.get((h, e), (0, 0))
    if g < MIN_PAIR:
        return None
    return {"id": e, "adv": round(pct(eng.advantage(h, e)), 2),
            **_rates(g, w, sigmoid(eng.base[h] - eng.base[e]))}


def _rates(g: int, w: int, expected: float) -> dict:
    """实战胜率、近似 95% 误差、偏离期望几个标准误。"""
    p = w / g
    se = math.sqrt(p * (1 - p) / g)
    z = (p - expected) / se if se else 0.0
    return {"wr": round(p * 100, 1), "games": g, "ci": round(1.96 * se * 100, 1), "z": round(z, 1)}


class Service:
    """网页（webui 的 /api/counters）调的入口。统计 / 知识库第一次用到才读，数据文件换了（update 以后）自动重读；
    测试里用 stats_fn / kb_fn / db 换成人造数据"""

    def __init__(self, cfg: Config, db=None, stats_fn=None, kb_fn=None):
        self.cfg = cfg
        self._db = db
        self._stats_fn = stats_fn or (lambda: stats_mod.load_stats(self.cfg))
        self._kb_fn = kb_fn or kb.KnowledgeBase.load
        self._stamp_fn = (lambda: None) if stats_fn else self._file_stamp
        self._lock = threading.Lock()
        self._stamp = None
        self._loaded = False
        self._stats: dict = {}
        self._eng: Engine | None = None
        self._kb: kb.KnowledgeBase | None = None
        self._tags: dict[int, dict] = {}
        self._ids: list[int] = []
        self._heroes: dict[int, dict] = {}       # 英雄 id → hero() 的结果
        self._pairs: list[dict] | None = None

    def _file_stamp(self):
        """补丁、统计文件和知识库文件任一变化都重读，换版下载期间不返回旧榜。"""
        out = [stats_mod.known_patch()]
        for p in (stats_mod.stats_path(self.cfg), kb.KB_DIR / "kb.json"):
            out.append(p.stat().st_mtime_ns if p.exists() else 0)
        return tuple(out)

    def _load(self) -> None:
        stamp = self._stamp_fn()
        if self._loaded and stamp == self._stamp:
            return
        if self._db is None:
            self._db = assets.load_heroes()
        self._stats = self._stats_fn()                      # 没有统计文件：FileNotFoundError，webui 回「先 update」
        self._eng = Engine(self._db, self._stats)
        self._kb = self._kb_fn()
        self._ids = [h.id for h in self._db if self._eng.games.get(h.id, 0) >= MIN_GAMES]
        self._tags, self._heroes = {}, {}
        self._pairs = None
        self._stamp, self._loaded = stamp, True

    def _tags_of(self, hid: int) -> dict | None:
        """没有知识库 / 知识库里没这个英雄（刚出的新英雄）：None，这个对位就不给机制理由"""
        h = self._kb.heroes.get(hid) if self._kb else None
        if h is None:
            return None
        if hid not in self._tags:
            self._tags[hid] = tags_of(h)
        return self._tags[hid]

    def index(self) -> dict:
        """英雄列表（自身胜率 / 局数）+ 这份数据是什么（版本、段位、局数）"""
        with self._lock:
            self._load()
            eng, st = self._eng, self._stats
            ranks = [player.MEDALS[r] for r in (st.get("rank_min"), st.get("rank_max")) if r in player.MEDALS]
            return {
                "patch": st.get("patch"), "kb_patch": self._kb.patch if self._kb else None,
                "since": bool(st.get("since")),            # True = 只算了当前版本上线以后的局
                "matches": st["matches"], "days": st.get("days"), "fetched_at": st.get("fetched_at"),
                "rank": "～".join(dict.fromkeys(ranks)) or "全部段位", "min_pair": MIN_PAIR,
                "heroes": [{"id": i, "name": self._db.by_id[i].name_cn, "en": self._db.by_id[i].name_en,
                            "aliases": self._db.aliases[i],
                            "attr": self._db.by_id[i].attr, "wr": round(sigmoid(eng.base[i]) * 100, 1),
                            "games": eng.games[i]} for i in self._ids],
            }

    def pairs(self) -> dict:
        """同队组合的基准是两人自身强度相加；展示配合本身，不乘推荐打分的 W_SYN。"""
        with self._lock:
            self._load()
            if self._pairs is None:
                eng, ids = self._eng, set(self._ids)
                rows = []
                for (a, b), (g, w) in eng._syn.items():  # sources.stats 按 a < b 聚合
                    # 同队局数由搭配页筛选，保留冷门组合；克制页仍用 MIN_PAIR。
                    if g <= 0 or a not in ids or b not in ids:
                        continue
                    expected = sigmoid(eng.base[a] + eng.base[b])
                    rows.append({"a": a, "b": b, "syn": round(pct(eng.synergy(a, b)), 2),
                                 "expected": round(expected * 100, 1), **_rates(g, w, expected)})
                self._pairs = rows
            return {"pairs": self._pairs}

    def hero(self, hid: int) -> dict:
        """{id, rows: [{id 对手, adv, wr, games, ci, z, good: 我压他的机制理由, bad: 他压我的}]}；不认识的英雄 LookupError"""
        with self._lock:
            self._load()
            if hid not in self._ids:
                raise LookupError(f"没有英雄 {hid} 的克制数据（不认识，或者这个版本局数太少）")
            if hid not in self._heroes:
                mine, me = self._tags_of(hid), self._kb.heroes.get(hid) if self._kb else None
                rows = []
                for e in self._ids:
                    row = pair_row(self._eng, hid, e) if e != hid else None
                    if row is None:
                        continue
                    theirs = self._tags_of(e)
                    if mine is not None and theirs is not None:
                        him = self._kb.heroes[e]
                        row["good"], row["bad"] = why(me, him, mine, theirs), why(him, me, theirs, mine)
                    else:
                        row["good"], row["bad"] = [], []
                    rows.append(row)
                self._heroes[hid] = {"id": hid, "rows": rows}
            return self._heroes[hid]
