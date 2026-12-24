"""选人推荐打分。

所有量都在 logit（对数几率）空间里相加，最后换回胜率：
  得分(h) = 英雄自身强度 + Σ 对位权重(e) × 对每个敌方英雄的克制优势 + w_syn × Σ 与每个队友的配合
          − 被反制风险 + 熟练度加成

对位权重：大概率和我对线的敌方英雄（按它的主位置推断）权重更高。
被反制风险：对面还没选的英雄里最克 h 的几个的平均优势 × 对面剩余手数；选得越早，越怕后手被针对。

克制优势 = 实际对位胜率 与「按双方自身强度推算的期望胜率」之差。
样本少的对位用贝叶斯收缩拉回期望值，避免 30 局 70% 胜率这种噪声霸榜。

卡片上的胜率只算候选英雄自己（其余 9 人当平均水平）；叠加层顶上的「阵容」胜率是已选的整个阵容（Engine.draft_rest + 阵营，
advisor.draft_rate），和回测里预测整局胜负的是同一个式子（backtest.predict_drafts）。
"""
from __future__ import annotations

import itertools
import math
from collections import defaultdict
from dataclasses import dataclass, field

from ..core.heroes import Hero, HeroDB

# 收缩强度 = 单局噪声方差 / 真实效应方差：单局方差 0.25（=2500 个百分点²），
# 真实克制效应大致在 ±2.5 个百分点 → 2500 / 6.25 = 400；配合效应更小（±1.5）→ 约 1100。
# 样本 ≈ K 局时实际与期望各占一半。
K_VS = 400
K_SYN = 1100
# 配合和克制算法一样（实际 − 应有，再按样本收缩），收缩已经按配合样本少、效应小处理过，不再额外打折：
# 玩家 2026-10-30 要「克制 2.1 和配合 2.1 等价」。回测（1738 场样本外）0.7 → 1.0：区分度 +0.0012（95% 区间 −0.0007 ~ +0.0032），没有可测的差别。
# 2026-11-09 玩家看了同行 gg-go-next（克制合计 + 0.5 × 配合合计）要「试试 0.5」：3000 场样本外同批配对（docs/research/syn-weight/），
# 0.5 比 1.0 区分度 +0.0018（95% 区间 −0.0004 ~ +0.0041）、阵容准确率 58.47% vs 58.03%、对数损失 −0.0010（−0.0023 ~ +0.0003）：
# 三项方向都略好，但都没出噪声范围。改成 0.5；卡片上每个队友的配合数（「配 X」「配合」那排）仍是原值，「配合」合计那一步是减半后的
W_SYN = 0.5
# 2026-10-25 玩家要求只按英雄本身（强度、克制、配合）排，不看自己打了几局：下面两项加分关掉（原 0.04 / 0.08）
POOL_BONUS = 0.0        # 手写英雄池里的英雄加分（0.04 ≈ 1 个百分点）
FAMILIAR_BONUS = 0.0    # 近期天梯打满 FAMILIAR_FULL 局的英雄加分（0.08 ≈ 2 个百分点），按局数线性
FAMILIAR_FULL = 20
FAMILIAR_MIN = 3        # 近期少于 3 局不算「你的英雄」
K_ME = 40               # 个人胜率噪声很大（还掺着队友），收缩得很狠：20 局 70% 也只算一点点
W_ME = 0.0              # 2026-10-24 玩家要求不看个人胜率（原 0.5）
MIN_GAMES = 300         # 统计期内总场次低于此的英雄（刚出的新英雄等）不推荐
POS_SHARE_MIN = 0.10    # 有分位置数据时：英雄至少 10% 的局打这个位置才推荐
K_POS = 300             # 分位置胜率的收缩强度
# 冷门打折（2026-10-25 玩家要求，10-30 按玩家局数数据改成最多扣 2 点）：冷门英雄 / 冷门位置（米波、维萨吉）原来假设是绝活玩家抬高的。
# 查了 7000 局米波 / 维萨吉玩家打这个英雄的生涯局数（HANDOFF 43.2）：比主流多赢的 4~7 点里绝活只占 0.5~0.9 点（95% 区间上限 1.4~2.5），
# 其余是英雄本身强，所以原来按比例砍高出 50% 的部分（米波中单 −4.5、维萨吉中单 −6.2）砍多了。
# 保留一点（玩家：会玩的人多半是看阵容才选它，胜率里掺着「挑了好阵容」，盲选不一定有；先定 1 点，玩家嫌米波 / 维萨吉出现得多，改 2 点）：
# 门槛 = 倒数第 COLD_RANK 个英雄的总选取率（每次更新数据跟着变；玩家要倒数 40 个，去掉还剩 80 多个），这个位置的选取率 / 门槛 = k，
# 扣 COLD_MAX ×（1 − k），最多扣到 50%；低于 50% 的不动（弱就是弱）。主流英雄（选取率 ≥ 门槛）不扣。
# 只影响「自身强度」这一项，克制 / 配合的期望值仍用原始胜率（否则冷门英雄对谁都会显得「克」）。
COLD_RANK = 40
COLD_MAX = 0.08         # logit，≈ 2 个百分点
# 下面两项 2026-10-21 回测调参：0.5 / 1.0 的对线加权、0.03~0.3 的反制扣分都没有带来可测的提升
# （区分度变化 ±0.003，噪声约 ±0.01），所以默认关闭，只保留「易被反制」的文字提示。
W_LANE = 0.0            # 对线对手的额外克制权重
W_RISK = 0.0            # 被反制风险的权重
RISK_TOP = 3            # 取最克我的前几个还没被选的英雄
RISK_HINT = 4.0         # 对面还剩 ≥3 手、且有英雄克我 ≥ 4 个百分点时，在理由里提示
# 强克制（玩家 2026-11-08：对面有小强还推荐了黑鸟——黑鸟怕小强 −5.4，靠自身 54.6% 撑到 50.4% 留在「推荐」里）：
# 被某个已选敌人克到 AVOID_COUNTER 个百分点以上的，综合胜率再高也不推荐（advisor.drop_countered，列在「被克太狠，没推荐」，不分对面位置——小强就是四号位）；
# 反过来克对面某个 1~3 号位 HARD_COUNTER 个百分点以上的标「强克」，「克制最强」两组排前面（advisor._by_situational）。
# 门槛同日玩家定：「大概 3 个点其实就非常克制了，改到 2 个点就不建议吧」，再改「改到 2.5 试试」（最初 4 / 4）。
# 全部约 1.6 万对对位里 ≤ −2.5 的约占 5.1%（每个英雄平均约 6 个克星；−2 是 8.9%、约 11 个），≥ 3 的约 2.8%（约 3.6 个）；≤ −4 才 0.9%，黑鸟怕小强 −5.4 排在前 20 名
AVOID_COUNTER = 2.5
HARD_COUNTER = 3.0
# 克制等级 S~F（2026-11-09 玩家看了同行 gg-go-next 的等级觉得有意思）：按「对已选敌人的克制合计 ÷ √敌人数」分档。
# 除以 √k 是因为 k 个对位的平均会随人数变窄（2026-11-09 实查：1 个敌人时第 90 百分位 +1.87，5 个时平均只有 +0.85），
# 合计 / √k 不管几个敌人都和单个对位同一个分布，档位才不会「敌人越多越难拿 S」。
# 档位线 = 全部约 1.6 万对对位（收缩后、百分点）的第 90 / 75 / 50 / 25 / 10 百分位（2026-11-09：+1.88 / +0.96 / 0 / −0.96 / −1.88），
# 也就是 S 前 10%、A 10~25%、B 25~50%、C 50~75%、D 75~90%、F 最后 10%。gg-go-next 的线（平均 ≥2 S）是按没收缩的胜率差定的，不能照搬。
# 只看克制、不含配合和自身强度；数据更新后分布变化不大，大改统计方法时重查。
GRADE_CUTS = ((1.9, "S"), (1.0, "A"), (0.0, "B"), (-1.0, "C"), (-1.9, "D"))


def grade_of(z: float) -> str:
    """合计 ÷ √人数（百分点）→ S~F，见 GRADE_CUTS"""
    return next((g for cut, g in GRADE_CUTS if z >= cut), "F")
# 我的位置 → 和我对线的敌方位置（优势路 1+5 对劣势路 3+4，中路对中路）
LANE_OPPONENTS = {1: (3, 4), 2: (2,), 3: (1, 5), 4: (1, 5), 5: (3, 4)}
# 天辉自带的优势（logit），只进叠加层顶上的「阵容」胜率，不影响排名（同一手的候选都在同一边）。
# 回测（backtest 第五节）里拟合的截距：2026-10-30 5950 场样本外 +0.133 ±0.052（≈ +3.3 个百分点），见 HANDOFF 第 44 节
RADIANT_EDGE = 0.13
SIDE_NAMES = {"radiant": "天辉", "dire": "夜魇"}

POSITION_NAMES = {1: "一号位", 2: "中单", 3: "三号位", 4: "四号位", 5: "五号位"}
POSITION_STEP = "位置"   # breakdown 里「打这个位置」那一步的名称（calc_text 换成具体位置名）


def logit(p: float) -> float:
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def pct(x: float) -> float:
    """logit 增量 → 近似胜率百分点（在 50% 附近）"""
    return x * 25


@dataclass
class Suggestion:
    hero: Hero
    score: float                       # 综合 logit
    base: float                        # 英雄自身强度（logit）
    vs: list[tuple[Hero, float]] = field(default_factory=list)    # (敌方, 优势 logit)
    syn: list[tuple[Hero, float]] = field(default_factory=list)   # (队友, 配合 logit)
    in_pool: bool = False
    risk: float = 0.0                  # 被反制风险扣分（logit，正数）
    counters: list[tuple[Hero, float]] = field(default_factory=list)  # 对面还能选的、最克我的英雄 (英雄, 优势)
    enemies_left: int = 5
    my_games: int = 0                  # 我近期天梯用这个英雄的局数 / 胜场
    my_wins: int = 0
    unfamiliar: tuple[int, int] | None = None   # 不熟：选它的人生涯这个英雄 (局数, 胜场) 不到 cfg.familiar_games（advisor 填，只提示）
    # 综合分的组成（logit，给玩家看「胜率怎么来的」，见 breakdown）：自身强度 base 之前的两步、克制合计、配合合计（已乘 W_SYN）
    overall: float | None = None       # 英雄整体强度（不分位置）
    at_pos: float | None = None        # 加上这个位置相对整体的胜率差（还没按局数收缩）
    counter: float = 0.0
    synergy: float = 0.0
    cores: frozenset[int] | None = None   # 对面 1~3 号位的英雄 id（advisor 按分路猜的 / 玩家定的填）；None = 不分位置，「强克」谁都算
    lane: list = field(default_factory=list)   # [(和我对线的敌方英雄, lanes.LaneEdge)]，advisor 填；只显示、不进综合分

    @property
    def winrate(self) -> float:
        return sigmoid(self.score) * 100

    @property
    def hard_by(self) -> tuple[Hero, float] | None:
        """最狠克我的已选敌人 (英雄, 优势)，克我 ≥ AVOID_COUNTER 个百分点才算；没有就 None"""
        worst = min(self.vs, key=lambda t: t[1], default=None)
        return worst if worst and pct(worst[1]) <= -AVOID_COUNTER else None

    @property
    def hard_over(self) -> list[tuple[Hero, float]]:
        """我强克的已选敌人（克 ≥ HARD_COUNTER 个百分点），从大到小。只算对面 1~3 号位（cores）：
        玩家 2026-11-08「这个克制尽量针对对手的 1、2、3 号位，不然这个克制不好」——克辅助换不来多少"""
        return [(h, v) for h, v in sorted(self.vs, key=lambda t: -t[1])
                if pct(v) >= HARD_COUNTER and (self.cores is None or h.id in self.cores)]

    @property
    def counter_grade(self) -> tuple[str, float] | None:
        """克制等级 (S~F, 合计 ÷ √敌人数 的百分点)，见 GRADE_CUTS；还没有已选敌人时 None"""
        if not self.vs:
            return None
        z = sum(pct(v) for _, v in self.vs) / math.sqrt(len(self.vs))
        return grade_of(z), z

    @property
    def countered_grade(self) -> tuple[str, float] | None:
        """被克等级：对面已选英雄克这个候选多狠（S = 被克最狠，F = 几乎克不动）。数据里「A 克 B」和「B 克 A」正好相反，
        所以就是 counter_grade 反过来（克 S ↔ 被克 F）；玩家 2026-11-09 要两个方向都写出来，一眼看清方向"""
        g = self.counter_grade
        return None if g is None else (grade_of(-g[1]), -g[1])

    @property
    def situational(self) -> float:
        """这局阵容带来的加减（克制 + 配合 − 反制风险，logit）：综合分去掉英雄自身强度"""
        return self.score - self.base

    def breakdown(self) -> list[tuple[str, str, float]]:
        """最终胜率怎么来的：[(种类, 名称, 数值)]，第一项是起点「整体」胜率（%），后面每项是依次加上去的变化（百分点），
        加起来正好等于 winrate。种类 = start 整体 / pos 打这个位置 / shrink 冷门打折 / base 自身强度（小计，不参与相加）/
        counter 克制 / syn 配合 / other 其他（反制扣分、英雄池加分，现在都关着）。
        打分是在 logit 里依次相加的，这里每加一项就换回胜率算差，所以胜率越高、同样的克制换来的百分点越少，
        各项加起来不会有误差；但和「对位」里单个敌人的百分点（按 50% 附近换算）直接相加会差一点。"""
        overall = self.base if self.overall is None else self.overall
        at_pos = self.base if self.at_pos is None else self.at_pos
        steps = [("pos", POSITION_STEP, at_pos), ("shrink", "冷门打折", self.base),
                 ("counter", "克制", self.base + self.counter), ("syn", "配合", self.base + self.counter + self.synergy),
                 ("other", "其他", self.score)]
        out = [("start", "整体", sigmoid(overall) * 100)]
        prev = overall
        for kind, name, cum in steps:
            out.append((kind, name, (sigmoid(cum) - sigmoid(prev)) * 100))
            prev = cum
            if kind == "shrink":
                out.append(("base", "自身", sigmoid(self.base) * 100))
        return out

    @property
    def situational_pct(self) -> float:
        """克制 + 配合（+ 其他）合计多少个百分点：最终胜率 − 自身（和 breakdown 各项加起来一致）。「针对这局」按这个排"""
        return self.winrate - sigmoid(self.base) * 100

    def calc_text(self, position_name: str = "这个位置") -> str:
        """一行字的算法：「自身 52.4%（整体 51.0、一号位 +2.0、冷门打折 −0.6）＋克制 6.2 ＋配合 3.1 ＝ 61.7%」，小于 0.05 的项不写"""
        b = {k: (n, v) for k, n, v in self.breakdown()}
        sub = [f"整体 {b['start'][1]:.1f}"] + [f"{position_name if k == 'pos' else b[k][0]} {b[k][1]:+.1f}"
                                               for k in ("pos", "shrink") if abs(b[k][1]) >= 0.05]
        text = f"自身 {b['base'][1]:.1f}%（{'、'.join(sub)}）"
        for k in ("counter", "syn", "other"):
            if abs(b[k][1]) >= 0.05:
                text += f"{'＋' if b[k][1] >= 0 else '－'}{b[k][0]} {abs(b[k][1]):.1f} "
        return text + f"＝ {self.winrate:.1f}%"

    def reason_parts(self) -> list[tuple[str, str]]:
        """推荐理由的各段：[(种类, 文字)]，种类 = unfamiliar 不熟 / hard 强克 / good 克 / syn 配 / bad 怕 / risk 易被反制 /
        meta 版本强势 / me 个人 / pool 英雄池。「不熟」放最前面：胜率是会玩的人打出来的，不熟的人拿去不一定有这么多"""
        parts = []
        if self.unfamiliar is not None:
            g, _ = self.unfamiliar
            parts.append(("unfamiliar", f"不熟：生涯 {g} 局" if g else "不熟：没玩过"))
        hard = self.hard_over[:2]
        if hard:
            parts.append(("hard", "强克 " + "、".join(f"{h.name_cn}({pct(v):+.1f}%)" for h, v in hard)))
        good = [(h, v) for h, v in sorted(self.vs, key=lambda t: -t[1])
                if pct(v) >= 0.8 and h not in {x for x, _ in hard}][:2 - len(hard)]
        bad = [(h, v) for h, v in sorted(self.vs, key=lambda t: t[1]) if pct(v) <= -1.5][:1]
        team = [(h, v) for h, v in sorted(self.syn, key=lambda t: -t[1]) if pct(v) >= 1.0][:1]
        unteam = [(h, v) for h, v in sorted(self.syn, key=lambda t: t[1]) if pct(v) <= -1.5][:1]   # 负配合（和「但怕」一样的门槛）
        if good:
            parts.append(("good", "克 " + "、".join(f"{h.name_cn}({pct(v):+.1f}%)" for h, v in good)))
        if team:
            parts.append(("syn", "配 " + "、".join(f"{h.name_cn}({pct(v):+.1f}%)" for h, v in team)))
        if bad:
            parts.append(("bad", "但怕 " + "、".join(f"{h.name_cn}({pct(v):+.1f}%)" for h, v in bad)))
        if unteam:
            parts.append(("bad", "不配 " + "、".join(f"{h.name_cn}({pct(v):+.1f}%)" for h, v in unteam)))
        hard = [(h, v) for h, v in self.counters if pct(v) >= RISK_HINT]
        if self.enemies_left >= 3 and hard:
            parts.append(("risk", "易被反制：" + "、".join(f"{h.name_cn}({pct(v):+.1f}%)" for h, v in hard[:2])))
        why = [k for k, _ in parts if k != "unfamiliar"]
        if not why and pct(self.situational) >= 1.0:      # 单个都不显著，但几个小克制 / 配合加起来不少
            parts.append(("good", f"克制 + 配合合计 {pct(self.situational):+.1f}%"))
        elif not why:
            parts.append(("meta", f"版本强势（自身 {sigmoid(self.base) * 100:.1f}%）"))
        if self.unfamiliar is None:                       # 不熟时已经说了生涯局数，近期局数不再重复
            if self.my_games:
                parts.append(("me", f"你近期 {self.my_games} 局 {self.my_wins / self.my_games:.0%}"))
            elif self.in_pool:
                parts.append(("pool", "你的英雄池"))
        return parts

    def reason(self) -> str:
        return "；".join(t for _, t in self.reason_parts())


class Engine:
    def __init__(self, db: HeroDB, stats: dict,
                 positions: dict[int, dict[int, tuple[int, int]]] | None = None):
        """positions = {英雄 id: {位置: (局数, 胜场)}}（STRATZ），没有时用定位标签粗筛"""
        self.db = db
        self.positions = positions
        self.matches = stats["matches"]
        self.patch = stats.get("patch")
        self.since_patch = bool(stats.get("since"))
        self._vs = {(a, b): (g, w) for a, b, g, w in stats["vs"]}
        self._syn = {(a, b): (g, w) for a, b, g, w in stats["syn"]}

        games, wins = defaultdict(int), defaultdict(int)
        for (a, _), (g, w) in self._vs.items():
            games[a] += g
            wins[a] += w
        # 每局里一个英雄对上 5 个敌人，所以这里的局数是真实局数的 5 倍
        self.games = {h: g // 5 for h, g in games.items()}
        self.total = max(1, sum(self.games.values()) // 10)      # 统计期内总局数（每局 10 个英雄），算选取率用
        rates = sorted(g / self.total for g in self.games.values() if g >= MIN_GAMES)
        self.cold_rate = rates[COLD_RANK - 1] if len(rates) >= COLD_RANK else 0.0   # 冷门打折门槛；英雄不够 COLD_RANK 个时不打折
        self.base = {h: logit((wins[h] + 50) / (games[h] + 100)) for h in games}
        self._adv: dict[tuple[int, int], float] = {}
        self._counter_order: dict[int, list[int]] = {}

    def advantage(self, h: int, e: int) -> float:
        """h 对上 e 的克制优势（logit，正 = h 克 e）"""
        key = (h, e)
        if key not in self._adv:
            self._adv[key] = self._advantage(h, e)
        return self._adv[key]

    def _advantage(self, h: int, e: int) -> float:
        expect = self.base.get(h, 0) - self.base.get(e, 0)
        g, w = self._vs.get((h, e), (0, 0))
        wr = (w + K_VS * sigmoid(expect)) / (g + K_VS)
        return logit(wr) - expect

    def synergy(self, a: int, b: int) -> float:
        expect = self.base.get(a, 0) + self.base.get(b, 0)
        g, w = self._syn.get((min(a, b), max(a, b)), (0, 0))
        wr = (w + K_SYN * sigmoid(expect)) / (g + K_SYN)
        return logit(wr) - expect

    def base_at(self, h: int, position: int) -> float:
        """英雄打这个位置的强度：整体强度 + 该位置相对整体的胜率差（来自 STRATZ，收缩过），
        再按这个位置的选取率给冷门的打折，见 COLD_MAX"""
        return self.base_parts(h, position)[2]

    def base_parts(self, h: int, position: int) -> tuple[float, float, float]:
        """(整体强度, 加上位置差, 再给冷门打折 = base_at)，logit；给 Suggestion.breakdown 显示每一步"""
        overall_base = base = self.base.get(h, 0)
        share = self.position_share(h, position)
        n = self.games.get(h, 0) * (1 if share is None else share)    # 没有分位置数据时按总局数
        per = (self.positions or {}).get(h)
        if per:
            g_all = sum(g for g, _ in per.values())
            w_all = sum(w for _, w in per.values())
            overall = (w_all + 50) / (g_all + 100)
            g, w = per.get(position, (0, 0))
            base += logit((w + K_POS * overall) / (g + K_POS)) - logit(overall)
        k = min(1.0, n / self.total / self.cold_rate) if self.cold_rate else 1.0   # 这个位置的选取率 / 门槛
        return overall_base, base, (max(0.0, base - COLD_MAX * (1 - k)) if base > 0 else base)

    def position_share(self, h: int, position: int) -> float | None:
        per = (self.positions or {}).get(h)
        if not per:
            return None
        total = sum(g for g, _ in per.values())
        return per.get(position, (0, 0))[0] / total if total else 0.0

    def personal(self, h: int, games: int, wins: int, position: int | None = None) -> float:
        """我用这个英雄比该分段平均水平好多少（logit），没局数时为 0"""
        if not games:
            return 0.0
        expect = self.base_at(h, position) if position else self.base.get(h, 0)
        wr = (wins + K_ME * sigmoid(expect)) / (games + K_ME)
        return logit(wr) - expect

    def lane_weight(self, e: int, position: int) -> float:
        """敌方 e 对「打 position 的我」的对位权重：1 + W_LANE × e 打我对线位置的概率"""
        if not W_LANE:
            return 1.0
        share = sum(self.position_share(e, p) or 0 for p in LANE_OPPONENTS[position])
        return 1 + W_LANE * share

    def counter_risk(self, h: int, taken: set[int], remaining: int) -> tuple[float, list[tuple[int, float]]]:
        """(扣分, [(最克 h 的还没被选的英雄 id, 优势)])。remaining = 对面还剩几手"""
        # 同一份统计里克星顺序固定（同分按 id 降序），换位置、猜最后一手时只需跳过已选和禁用的英雄。
        if h not in self._counter_order:
            pool = (e for e in self.base if e != h and self.games.get(e, 0) >= MIN_GAMES)
            self._counter_order[h] = sorted(pool, key=lambda e: (self.advantage(e, h), e), reverse=True)
        available = (e for e in self._counter_order[h] if e not in taken)
        counters = [(e, self.advantage(e, h)) for e in itertools.islice(available, RISK_TOP)]
        if not counters or remaining <= 0:
            return 0.0, counters
        return W_RISK * remaining * sum(v for _, v in counters) / len(counters), counters

    def fits(self, hero: Hero, position: int) -> bool:
        share = self.position_share(hero.id, position)
        if share is not None:
            return share >= POS_SHARE_MIN
        return self.fits_by_roles(hero, position)

    @staticmethod
    def fits_by_roles(hero: Hero, position: int) -> bool:
        """没有分位置数据时的粗筛。OpenDota 的定位标签按重要性排序但很宽（斧王也挂着 Carry），
        所以主要看前两个标签。"""
        r = hero.roles
        support = "Support" in r[:2]
        if position == 1:
            return r[0] == "Carry" and not support
        if position == 2:
            return not support and bool({"Carry", "Nuker"} & set(r[:2]))
        if position == 3:
            return not support and ("Initiator" in r[:3] or (r[0] != "Carry" and "Durable" in r[:2]))
        if position == 4:
            return "Support" in r or (r[0] in ("Initiator", "Disabler", "Nuker") and "Carry" not in r[:2])
        return r[0] == "Support" or (support and r[0] != "Carry")

    def suggest(self, *, position: int, allies: list[Hero] = (), enemies: list[Hero] = (),
                bans: list[Hero] = (), pool: list[Hero] = (), only_pool: bool = False,
                history: dict[int, tuple[int, int]] | None = None, history_by_position: bool = False,
                position_filter: bool = True, top: int | None = 5) -> list[Suggestion]:
        """pool = 手写英雄池（不受位置筛选限制）；history = {英雄 id: (近期局数, 胜场)}，
        近期打过 FAMILIAR_MIN 局以上的也算你的英雄。history_by_position=True 表示 history
        已经只含你在这个位置的局，这些英雄你真打过这个位置，不再过位置筛选；否则仍要过筛。"""
        taken = {h.id for h in (*allies, *enemies, *bans)}
        manual = {h.id for h in pool}
        history = {h: gw for h, gw in (history or {}).items() if gw[0] >= FAMILIAR_MIN}
        out = []
        for hero in self.db:
            if hero.id in taken or self.games.get(hero.id, 0) < MIN_GAMES:
                continue
            trusted = hero.id in manual or (history_by_position and hero.id in history)
            if position_filter and not trusted and not self.fits(hero, position):
                continue
            mine = hero.id in manual or hero.id in history
            if only_pool and (manual or history) and not mine:
                continue
            g, w = history.get(hero.id, (0, 0))
            overall, at_pos, base = self.base_parts(hero.id, position)
            s = Suggestion(hero, 0.0, base, in_pool=mine, my_games=g, my_wins=w, overall=overall, at_pos=at_pos)
            s.vs = [(e, self.advantage(hero.id, e.id)) for e in enemies]
            s.syn = [(a, self.synergy(hero.id, a.id)) for a in allies]
            s.enemies_left = 5 - len(enemies)
            s.risk, counters = self.counter_risk(hero.id, taken, s.enemies_left)
            s.counters = [(self.db.by_id[e], v) for e, v in counters if e in self.db.by_id]
            s.counter = sum(self.lane_weight(e.id, position) * v for e, v in s.vs)
            s.synergy = W_SYN * sum(v for _, v in s.syn)
            s.score = (s.base + s.counter + s.synergy - s.risk
                       + (POOL_BONUS if hero.id in manual else 0)
                       + FAMILIAR_BONUS * min(g, FAMILIAR_FULL) / FAMILIAR_FULL
                       + W_ME * self.personal(hero.id, g, w, position))
            out.append(s)
        out.sort(key=lambda s: -s.score)
        return out[:top]

    def draft_rest(self, allies: list[tuple[int, int | None]],
                   enemies: list[tuple[int, int | None]]) -> tuple[float, float]:
        """已选阵容的胜率（logit）：(我方, 对面)，没选的人当平均水平，见 advisor.draft_rate。
        allies / enemies = [(英雄 id, 位置)]，位置 None 时用整体强度。
        我方 = 各人自身强度 + 每人对每个敌人的克制 + 两两配合；对面 = −（各人自身强度 + 两两配合）"""
        own = lambda h, p: self.base_at(h, p) if p else self.base.get(h, 0)
        ally = (sum(own(h, p) for h, p in allies)
                + sum(self.advantage(a, e) for a, _ in allies for e, _ in enemies)
                + W_SYN * sum(self.synergy(a, b) for (a, _), (b, _) in itertools.combinations(allies, 2)))
        enemy = -(sum(own(h, p) for h, p in enemies)
                  + W_SYN * sum(self.synergy(a, b) for (a, _), (b, _) in itertools.combinations(enemies, 2)))
        return ally, enemy

    def threats(self, enemies: list[Hero], allies: list[Hero]) -> list[tuple[Hero, float]]:
        """敌方英雄对我方当前阵容的总克制（正 = 对我们威胁大），用于提示"""
        res = [(e, sum(self.advantage(e.id, a.id) for a in allies)) for e in enemies]
        return sorted(res, key=lambda t: -t[1])
