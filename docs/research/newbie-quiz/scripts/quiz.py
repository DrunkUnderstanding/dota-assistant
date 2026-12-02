"""给 Dota 2 新手出的综合小测：50 道单选（闭卷），基本规则 / 属性和伤害 / 控制状态 / 英雄技能 / 物品 / 地图资源 / 分工配合各来一点。

    python -X utf8 docs/research/newbie-quiz/scripts/quiz.py            # 约 3 秒
    python -X utf8 docs/research/newbie-quiz/scripts/quiz.py --refresh  # 重新下载游戏文本 / 更新日志

每道题的解析都引用官方原文，脚本逐条核对原文还在、对不上就报错停下（版本改了题要改）：
- 技能 / 物品：本地知识库（`kb hero` / `kb item` 能查到的那句，Valve datafeed）。
- 游戏内百科、加载提示、属性说明、不在知识库里的物品（侦察守卫、不朽之守护、大战斗号角）：游戏文本
  dota_schinese / abilities_schinese / tips_schinese（dotabuff/d2vpkr 镜像，缓存到 data/research/newbie-quiz/）。
- 版本改动：Valve datafeed 的 7.40 / 7.42 更新日志「全局改动」。
- 英雄默认视野 / 魔抗：知识库 kb.json 里全部英雄的数据现数。
- 不朽之守护的秒数：游戏文件 scripts/npc/items.txt（SteamDatabase 镜像）。
加载提示里有些数字已经过时（买活冷却、肉山复活时间、防御符文刷新），只引用和更新日志不冲突的几条。
输出 data/mockups/<版本>-新手综合测验.html（单文件，做完点「交卷」出分数和解析）、-题目.txt（贴群里用）、-答案.txt。
"""
import base64
import collections
import io
import json
import random
import re
import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
sys.path.append(site.getusersitepackages())
import requests  # noqa: E402
from PIL import Image  # noqa: E402

from dota_assistant import kb  # noqa: E402
from dota_assistant.core.config import DATA_DIR  # noqa: E402

PAGE = Path(__file__).resolve().parents[1] / "quiz.html"
OUT = DATA_DIR / "research" / "newbie-quiz"
LOC_URL = "https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization/"
LOC_FILES = ["dota_schinese.txt", "abilities_schinese.txt", "tips_schinese.txt"]
ITEMS_URL = "https://raw.githubusercontent.com/SteamDatabase/GameTracking-Dota2/master/game/dota/pak01_dir/scripts/npc/items.txt"
PATCH_URL = "https://www.dota2.com/datafeed/patchnotes?version={}&language=schinese"
PATCHES = ["7.40", "7.42"]
LETTERS = "ABCD"


def cached(name, url, refresh):
    p = OUT / name
    if refresh or not p.exists():
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        OUT.mkdir(parents=True, exist_ok=True)
        p.write_text(r.content.decode("utf-8-sig"), encoding="utf-8", newline="\n")
    return p.read_text(encoding="utf-8")


def clean(s):
    s = re.sub(r"<br\s*/?>", "", s)
    return re.sub(r"<[^>]+>", "", s).replace('\\"', '"').replace("%%", "%")


def load_loc(refresh):
    """游戏文本 {key 小写: 去掉标签的文字}"""
    out = {}
    for f in LOC_FILES:
        for m in re.finditer(r'^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"', cached(f, LOC_URL + f, refresh), re.M):
            out.setdefault(m.group(1).lower(), clean(m.group(2)))
    return out


def load_patch(refresh):
    """更新日志的全局改动，按版本 {版本: 全文}"""
    out = {}
    for v in PATCHES:
        d = json.loads(cached(f"patchnotes_{v}.json", PATCH_URL.format(v), refresh))
        lines = [clean(g.get("note", "")) + clean(g.get("info", "") or "")
                 for sec in d.get("general_notes") or [] for g in sec.get("generic", [])]
        out[v] = "\n".join(lines)
    return out


def item_value(items_txt, item, key):
    body = re.split(rf'\n\t"item_{item}"\s*\n\t\{{', items_txt, maxsplit=1)[1].split('\n\t"item_', 1)[0]
    return float(re.search(rf'"{key}"\s+"([\d.]+)"', body).group(1))


def main():
    refresh = "--refresh" in sys.argv
    loc = load_loc(refresh)
    pn = load_patch(refresh)
    items_txt = cached("items.txt", ITEMS_URL, refresh)
    raw = json.loads((DATA_DIR / "kb" / "kb.json").read_text(encoding="utf-8"))
    K = kb.KnowledgeBase.load()
    heroes = {h.key: h for h in K.heroes.values()}

    # ---- 引用原文：每句都核对真在出处里（返回原句，直接拼进解析）
    def L(key, text):
        v = loc[key.lower()]
        assert text in v, f"游戏文本 {key} 里没有「{text}」，现在是：{v}"
        return text

    def PN(ver, text):
        assert text in pn[ver], f"{ver} 更新日志里没有「{text}」"
        return text

    def AB(hero, ability, text):
        h = heroes[hero]
        e = next(a for a in h.abilities if a.name == ability)
        assert text in e.full_text(), f"{h.name}「{ability}」的说明里没有「{text}」，版本变了，题要改"
        return text

    def IT(k, text):
        src = K.items[k].full_text() if k in K.items else loc[f"dota_tooltip_ability_item_{k}_description"]
        assert text in src, f"物品 {k} 的说明里没有「{text}」，现在是：{src}"
        return text

    def hname(k):
        return heroes[k].name

    def iname(k):
        return K.items[k].name if k in K.items else loc[f"dota_tooltip_ability_item_{k}"]

    # 英雄默认数据：全部英雄里最常见的值，并且要占绝大多数
    def common(field):
        c = collections.Counter(h[field] for h in raw["heroes"])
        v, n = c.most_common(1)[0]
        assert n >= 0.9 * len(raw["heroes"]), (field, c)
        return v, n, len(raw["heroes"])

    day, nday, nh = common("sight_range_day")
    night, nnight, _ = common("sight_range_night")
    mres, nmres, _ = common("magic_resistance")
    aegis_t = item_value(items_txt, "aegis", "reincarnate_time")
    aegis_m = item_value(items_txt, "aegis", "disappear_time") / 60
    assert L("dota_tooltip_ability_item_aegis_description", "秒后在原地满血满魔复活")
    assert L("dota_tooltip_ability_item_aegis_description", "分钟内使用，否则不朽之守护将消失")
    # 河道强化神符的名字（界面上显示的那几个）
    rune_names = [L(f"DOTA_HUD_Rune_{k}", n) for k, n in [("DoubleDamage", "增伤"), ("Haste", "极速"), ("Illusion", "幻象"),
                                                          ("Invisibility", "隐身"), ("Regeneration", "恢复"), ("Arcane", "奥术"), ("Shield", "护盾")]]

    A, B, C, D, E, F, G = "基本规则", "属性和伤害", "控制和状态", "英雄技能", "物品", "地图和资源", "分工和配合"
    Q = [
        # ---- 一、基本规则
        dict(sec=A, q="一局 Dota 2 怎样才算赢？",
             opts=["摧毁对方基地里的遗迹", "先拿到 50 个人头", "推掉对方所有防御塔", "打死肉山 3 次"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_IntroStart_DefendTheAncient', 'Dota是5对5的团队游戏，达成胜利的条件是摧毁敌方的遗迹')}」。人头再多，拆不掉遗迹也赢不了。"),
        dict(keep=True, q="天辉的基地在地图的哪个角？",
             opts=["左上角", "左下角", "右上角", "右下角"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_IntroStart_RadiantVsDire', '天辉阵营的基地位于地图的左下角，夜魇阵营的基地位于右上角。')}」"),
        dict(q="你在天辉，「优势路」是哪一路？",
             opts=["上路", "中路", "下路", "看对面怎么分路"], a=2,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Lanes_SafeLaneOffLane_Desc', '天辉方的下路和夜魇方的上路通常被称为优势路。')}」优势路一般是 1 号位（大哥）和 5 号位去。"),
        dict(q="对线时，旁边的队友补到了一个敌方小兵（最后一下是他打的），站在附近的你能得到什么？",
             opts=["钱和经验都有", "只有经验，没有钱", "只有钱，没有经验", "什么都没有"], a=1,
             why=f"钱只给打最后一下的人：「{L('DOTA_Glossary_IntroLanes_LastHits', '对小兵完成最后一击将获得黄金')}」；经验附近的人都有：「{L('DOTA_Glossary_Experience_Intro', '只要附近有敌方或中立单位阵亡就能获得经验，不论是哪一方完成了击杀。')}」所以要练补刀。"),
        dict(q="自己的小兵血很少时，把它打死（反补），有什么用？",
             opts=["自己能拿到这个兵的钱", "对面拿不到这个兵的钱，经验也拿得少", "小兵会马上复活", "没有任何用"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_LastHits_Deny', '单位被反补后，敌方英雄获得的经验有所降低。')}」最后一下被你抢了，对面也就补不到这个兵的钱。加载提示：「{L('dota_tip_intermediate_15', '使敌人获得的金钱和经验都大打折扣')}」。"),
        dict(keep=True, q="大多数英雄的终极技能（大招）几级才能学？",
             opts=["1 级", "3 级", "6 级", "10 级"], a=2,
             why=f"游戏内百科：「{L('DOTA_Glossary_IntroHeroes_Abilities', '英雄拥有三个基础技能和一个强大的终极技能，终极技能会在6级时解锁。')}」所以 6 级前后常常是对线期第一个打架的时间点。"),
        dict(q="天赋树什么时候学？要不要花技能点？",
             opts=["每 5 级一个，要花技能点", "10、15、20、25 级各选一个，不花技能点", "只有 30 级才能学", "买阿哈利姆神杖才能学"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Talents_Desc', '天赋是强大的技能，英雄达到10、15、20、25级时可以学习。')}」「{L('DOTA_Glossary_Level_Points', '学习天赋不需要技能点。')}」7.40 起：「{PN('7.40', '天赋不再需要技能点进行升级')}」，27～30 级还能把另一边没选的补上。"),
        dict(q="已经冲进对面基地了，可遗迹怎么打都不掉血，为什么？",
             opts=["遗迹会无限回血", "遗迹前面的防御塔（两座四塔）还没拆，遗迹是无敌的", "只有英雄的技能能打遗迹", "要先打死肉山才能打遗迹"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Teamwork_Objectives_Towers_Desc', '敌方遗迹一直处于无敌状态，直到跟前的防御塔被摧毁后才会脱离无敌状态。')}」先拆四塔再打遗迹。"),

        # ---- 二、属性和伤害
        dict(sec=B, q="力量（红色属性）每加 1 点，英雄会多什么？",
             opts=["生命值和生命恢复", "攻击速度和护甲", "魔法值和魔法恢复", "移动速度"], a=0,
             why=f"游戏内属性说明：「{L('DOTA_HeroStats_Strength_Desc', '每点力量提供20点生命和0.1点/秒生命恢复。')}」力量高的英雄肉。"),
        dict(q="敏捷（绿色属性）每加 1 点，英雄会多什么？",
             opts=["生命值和生命恢复", "攻击速度和护甲", "魔法值和魔法恢复", "技能伤害"], a=1,
             why=f"游戏内属性说明：「{L('DOTA_HeroStats_Agility_Desc', '每点敏捷提供1攻击速度和0.16点护甲。')}」"),
        dict(q="智力（蓝色属性）每加 1 点，英雄会多什么？",
             opts=["攻击速度和护甲", "生命值和移动速度", "魔法值、魔法恢复和一点魔法抗性", "只有技能伤害"], a=2,
             why=f"游戏内属性说明：「{L('DOTA_HeroStats_Intelligence_Desc', '每点智力提供12点魔法，0.05点/秒魔法恢复和0.125%魔法抗性。')}」"),
        dict(q="力量英雄每加 1 点力量会多 1 点攻击力（主属性加成）。那「全才」英雄呢？",
             opts=["没有主属性，不加攻击力", "力量 / 敏捷 / 智力每加 1 点，攻击力都加 0.45", "力量 / 敏捷 / 智力每加 1 点，攻击力都加 1", "只有力量加攻击力"], a=1,
             why=f"游戏内说明：「{L('DOTA_Loadout_PrimaryAttribute_Strength_Tooltip', '力量型英雄每增加一点力量也会使攻击力提升1点')}」「{L('DOTA_Loadout_PrimaryAttribute_Universal_Tooltip', '全才型英雄每增加一点力量/敏捷/智力都会使攻击力提升0.45点')}」"),
        dict(q="堆护甲，能减少哪种伤害？",
             opts=["物理伤害（主要是普通攻击）", "魔法伤害", "纯粹伤害", "所有伤害"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_PhysicalDamage_Desc', '英雄受到物理伤害的数值能被护甲降低。')}」魔法伤害要靠魔法抗性：「{L('DOTA_Glossary_MagicalDamage_Desc', '魔法伤害会被单位的魔法抗性降低。')}」"),
        dict(q="「纯粹伤害」能被什么减少？",
             opts=["护甲", "魔法抗性", "护甲和魔法抗性都可以", "护甲和魔法抗性都减不了"], a=3,
             why=f"游戏内百科：「{L('DOTA_Glossary_PureDamage_Desc', '少数技能会造成纯粹伤害，直接作用于被作用的单位，无视护甲和魔法抗性。')}」不过开了黑皇杖这类减益免疫，会「{L('DOTA_Glossary_Advanced_CommonBuffs_SpellImmunity_Desc', '完全无视纯粹和反弹伤害')}」。"),
        dict(q="大多数英雄白天和晚上的视野范围是多少？",
             opts=[f"白天 {day}，晚上 {night}", "白天晚上一样", f"白天 {night}，晚上 {day}", f"白天 {day}，晚上 0（什么都看不见）"], a=0,
             why=f"知识库英雄数据：{nh} 个英雄里 {nday} 个白天视野 {day}、{nnight} 个晚上视野 {night}（少数英雄晚上看得更远）。晚上视野小很多，更容易被抓，也更好抓人。"),

        # ---- 三、控制和状态
        dict(sec=C, q="被「眩晕」的英雄会怎样？",
             opts=["只是走不动，还能放技能", "只是不能放技能", "所有动作被打断，不能移动也不能做任何动作", "只是看不见东西"], a=2,
             why=f"游戏内百科：「{L('DOTA_Glossary_Stun_Desc', '单位被眩晕后它的所有动作都会被打断，而且它在效果期间无法移动或执行任何动作。')}」"),
        dict(q="被「沉默」的时候，还能做什么？",
             opts=["什么都做不了", "能用物品（比如吃药、开黑皇杖），不能放技能", "能放技能，不能用物品", "只能原地站着"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Silence_Desc', '处于沉默作用下的单位无法使用其技能，但依然可以使用物品。')}」反过来，不能用物品、能放技能的叫「锁闭」。"),
        dict(q="对面英雄正在放持续施法的技能（比如水晶室女的大招「极寒领域」），下面哪种效果能打断它？",
             opts=["减速", "缴械", "眩晕", "普通攻击打他"], a=2,
             why=f"游戏内百科：「{L('DOTA_Glossary_Channeled_Desc', '持续施法技能可以被眩晕、恐惧和沉默打断。')}」水晶室女的大招是持续施法：「{AB('crystal_maiden', '极寒领域', '持续施法 - 以水晶室女为中心召唤100次随机冰爆轰炸敌人')}」。"),
        dict(items=["tpscroll"], q="对面正在用回城卷轴传送走，下面哪种效果能阻止或取消传送？",
             opts=["减速", "缠绕", "被普通攻击打中", "沉默"], a=1,
             why=f"回城卷轴注释：「{IT('tpscroll', '传送可以被缠绕类技能阻止或取消。')}」眩晕当然也能打断。加载提示：「{L('dota_tip_intermediate_42', '沉默和击退效果无法打断回城卷轴的传送过程。')}」"),
        dict(items=["black_king_bar"], q="开了黑皇杖（减益免疫）以后，下面哪句是对的？",
             opts=["普通攻击也打不到你了", "大多数敌方技能的负面效果对你无效，但少数技能（多是大招）能无视它", "所有伤害都免疫", "所有技能包括大招都对你无效"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Advanced_CommonBuffs_SpellImmunity_Desc', '敌人技能的负面效果不会影响减益免疫期间的单位。部分特殊技能（通常为英雄的终极技能）可以无视减益免疫')}」。黑皇杖：「{IT('black_king_bar', '持续时间内敌方技能的负面效果不会生效。')}」普通攻击照样能打你。"),

        # ---- 四、英雄技能
        dict(sec=D, heroes=["pudge"], q=f"{hname('pudge')}的「肉钩」钩中敌方英雄会怎样？",
             opts=["把对方拖到帕吉身边，并造成伤害", "把帕吉拉到对方身边", "让对方隐身", "把对方定在原地 5 秒"], a=0,
             why=f"技能说明：「{AB('pudge', '肉钩', '勾住第一个遭遇的单位，并将它拖到帕吉身边，如果是非远古单位会被秒杀，其他敌方单位则是受到伤害。')}」肉钩勾的是路上第一个单位，躲在小兵后面就安全。"),
        dict(heroes=["axe"], q=f"{hname('axe')}的「狂战士之吼」有什么效果？",
             opts=["给附近队友回血", "嘲讽附近的敌人，强迫他们攻击斧王", "把附近敌人推开", "让斧王隐身"], a=1,
             why=f"技能说明：「{AB('axe', '狂战士之吼', '斧王嘲讽附近的敌方单位，强迫他们攻击自己，同时获得额外护甲。')}」"),
        dict(heroes=["zuus"], q=f"{hname('zuus')}的大招「雷神之怒」能打到谁？",
             opts=["只打身边一个敌人", "所有敌方英雄，不管他们在地图哪里", "屏幕里看得到的敌人", "只打敌方小兵"], a=1,
             why=f"技能说明：「{AB('zuus', '雷神之怒', '用闪电打击所有敌方英雄，对他们造成伤害，无论他们身在何处。')}」所以血少的时候躲在家里也不安全。"),
        dict(heroes=["skeleton_king"], q=f"{hname('skeleton_king')}的大招「绝冥再生」是什么？",
             opts=["召唤一个骷髅大军", "阵亡后复活", "全图传送", "吸取敌人魔法"], a=1,
             why=f"技能说明：「{AB('skeleton_king', '绝冥再生', '冥魂大帝倒下后，他飞散的冥魂会重组，使他复活。')}」大招在的时候要杀他两次。"),
        dict(heroes=["lion"], q=f"{hname('lion')}的「妖术」打中敌人会怎样？",
             opts=["敌人被变成小动物，不能使用所有特殊能力", "敌人被拉到莱恩身边", "敌人掉一半魔法", "敌人隐身"], a=0,
             why=f"技能说明：「{AB('lion', '妖术', '将一个敌方单位变成人畜无害的动物，受害者无法使用所有特殊能力。')}」常说的「变羊」。"),
        dict(heroes=["crystal_maiden"], q=f"{hname('crystal_maiden')}的「奥术光环」给队友什么？",
             opts=["额外魔法恢复（全地图都有，离她近的更多）", "额外护甲", "额外攻击力", "额外移动速度"], a=0,
             why=f"技能说明：「{AB('crystal_maiden', '奥术光环', '地图上所有友方单位获得额外魔法恢复。水晶室女附近1200范围内友军获得更高的魔法恢复。')}」"),
        dict(heroes=["riki"], items=["dust"], q=f"对面{hname('riki')}开大招「刀光谍影」隐身了，下面哪件东西能让他现形？",
             opts=["侦察守卫", "显影之尘（粉）", "诡计之雾", "治疗药膏"], a=1,
             why=f"力丸大招：「{AB('riki', '刀光谍影', '力丸遁入阴影，变为隐身状态，主动攻击敌人后力丸将会显形。')}」显影之尘：「{IT('dust', '使其中的隐身单位现形')}」。侦察守卫只给视野，看不见隐身的；岗哨守卫和真视宝石也可以。"),

        # ---- 五、物品
        dict(sec=E, items=["tpscroll"], q="回城卷轴能传送到哪里？",
             opts=["任意一个队友身上", "地图上任何地方", "指定的友方建筑（双击直接回泉水）", "只能回泉水"], a=2,
             why=f"物品说明：「{IT('tpscroll', '经过3秒持续施法后传送到指定的友方建筑。')}」「{IT('tpscroll', '双击将直接传送至己方泉水。')}」所以队友在塔下被抓时，可以 TP 到塔去帮忙。"),
        dict(items=["blink"], q="闪烁匕首（跳刀）什么情况下会暂时用不了？",
             opts=["晚上", "刚被敌方英雄或肉山攻击后 3 秒内", "魔法不够的时候", "在河道里"], a=1,
             why=f"物品说明：「{IT('blink', '受到来自敌方英雄或肉山的攻击时，闪烁匕首将在3秒内无法使用。')}」所以跳刀是用来先手进场的，被打了再想跳走往往来不及。"),
        dict(items=["ward_observer", "ward_sentry"], q="侦察守卫（假眼）和岗哨守卫（真眼）有什么区别？",
             opts=["一模一样，只是颜色不同", "侦察守卫提供视野；岗哨守卫能看到隐身单位和敌方守卫，但本身不提供视野", "侦察守卫能看到隐身单位，岗哨守卫提供视野", "岗哨守卫能攻击敌人"], a=1,
             why=f"侦察守卫：「{IT('ward_observer', '放置隐形的侦察守卫来获得附近区域')}……范围内的视野」。岗哨守卫：「{IT('ward_sentry', '可以看到隐形的敌方单位和守卫。')}」「{IT('ward_sentry', '本身不提供视野。')}」排对面的假眼要插真眼。"),
        dict(items=["smoke_of_deceit"], q="开了诡计之雾（雾）以后，什么情况下会显形？",
             opts=["被敌方岗哨守卫照到", "发动攻击，或者靠近敌方英雄 / 防御塔", "靠近敌方小兵", "走进河道"], a=1,
             why=f"物品说明：「{IT('smoke_of_deceit', '发动攻击，或靠近敌方英雄或防御塔1025距离后将打破隐身效果。')}」而且「{IT('smoke_of_deceit', '潜行的隐身效果不受真实视域影响。')}」，真眼照不出来。"),
        dict(items=["aghanims_shard"], q="阿哈利姆魔晶是什么？",
             opts=["加大量属性的大件", "让英雄升级一个已有技能，或者多一个新技能", "死后复活一次", "永久加移动速度"], a=1,
             why=f"物品说明：「{IT('aghanims_shard', '使英雄升级一个已有技能，或新增一个技能。')}」每个英雄的魔晶效果不同，按住 Alt 看技能说明。"),
        dict(q="英雄有 6 格主物品栏、3 格背包。放在背包里的物品会怎样？",
             opts=["跟着英雄，但不生效、也不能用", "和主物品栏一样生效", "会被自动卖掉", "会送回泉水"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_Items_ShopItems_Description', '六个主要物品槽位，三个背包槽位')}」「{L('DOTA_Glossary_Items_Inventory_BackpackSlots_Desc', '背包中的物品会跟随英雄，但是处于不生效状态，并且无法使用。')}」从背包换到主物品栏还要冷却一会儿。"),
        dict(q="在线上（不在基地）买了东西，东西去了哪里？",
             opts=["直接出现在身上", "进了储藏处，可以让信使送过来", "没买成，钱退回", "掉在泉水里"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Items_Inventory_Stash_Desc', '英雄在基地商店范围之外购买物品时，物品就会进入储藏处。')}」信使：「{L('DOTA_Glossary_Items_Courier_Desc', '玩家可以在自己不在商店范围内时控制信使从储藏处中运送物品给英雄。')}」"),
        dict(q="中立物品怎么得到？",
             opts=["在神秘商店买", "清野收集狂石，攒够了自己挑效果打造", "打死敌方英雄掉落", "只有肉山会掉"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Items_NeutralItems_Description', '无法购买的特殊物品，而是使用狂石打造而来。清空中立生物营地可以为自身和随机队友收获狂石。')}」中立物品有自己的专属格子。"),

        # ---- 六、地图和资源
        dict(sec=F, q="下面哪个不是河道里刷的「强化神符」？",
             opts=["增伤神符", "极速神符", "赏金神符", "恢复神符"], a=2,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Runes_Power_Desc', '河道中都会产生强化神符')}」，有{'、'.join(rune_names)}几种。赏金神符是另一类，开局以后「{L('DOTA_Glossary_Map_Runes_Bounty_Desc', '赏金神符只会在野区产生')}」，拾取时全队都有钱。"),
        dict(q="你吃了一个赏金神符，谁拿到钱？",
             opts=["只有你", "你和离你最近的队友", "全队每个人都有", "对面也有一份"], a=2,
             why=f"加载提示：「{L('dota_tip_intermediate_56', '赏金神符为全队提供金钱奖励，与激活神符的英雄无关。')}」所以辅助去拿赏金符一点不亏。"),
        dict(q="智慧神龛启动以后，站在旁边能得到什么？",
             opts=["金钱", "自己和队里等级最低的队友都获得经验", "一个随机强化神符", "回满血和魔"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Structures_Shrine_Of_Wisdom_Desc', '每7分钟两个神龛都会分别启动。启动后站在神龛附近就能使自己和等级最低的队友同时获得经验。')}」"),
        dict(items=["aegis"], q="打死肉山，一定会掉什么？",
             opts=["奶酪", "不朽之守护（死后原地复活一次）", "阿哈利姆魔晶", "真视宝石"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Roshan_Aegis_Desc', '肉山阵亡时总是会掉落不朽之守护。')}」「{L('DOTA_Glossary_Map_Roshan_Shards_Desc', '第三次以及之后被击杀时还会掉落奶酪和刷新球碎片。')}」不朽之守护：死亡 {aegis_t:g} 秒后原地满血满魔复活，拿到后 {aegis_m:g} 分钟内没用上就会消失。"),
        dict(items=["horn_of_battle_greater", "aghanims_shard"], q="痛苦魔方（优势路附近那个会反弹伤害的方块）被打掉后掉什么？",
             opts=["不朽之守护", "每次都掉大战斗号角；第二次起还掉阿哈利姆魔晶", "奶酪和刷新球碎片", "什么都不掉，只给钱"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Tormentor_Horn_Desc', '痛苦魔方被消灭时总是会掉落大战斗号角。')}」「{L('DOTA_Glossary_Map_Tormentor_Shard_Desc', '第二次消灭痛苦魔方开始还会掉落阿哈利姆魔晶。')}」大战斗号角：「{IT('horn_of_battle_greater', '己方每条兵线召唤一波高级士兵')}」（7.42 新加）。"),
        dict(q="防御符文（小地图旁边那个按钮）是干什么的？",
             opts=["让己方所有建筑短时间无敌，并加强防御塔攻击", "全图看一眼有没有敌人", "让全队回城", "复活一个队友"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Structures_Glyph_Desc', '这个技能使所有建筑无敌，并且加强友方防御塔的攻击能力。')}」7.42 起「{PN('7.42', '现在拥有2点能量点数，充能时间为6分钟')}」。全图看有没有敌人的是旁边的「扫描」。"),
        dict(q="没带小兵去打对面二塔，塔掉血特别慢还会回血，为什么？",
             opts=["二塔有偷塔保护：周围没有我方小兵时，它受到的伤害减少并且回血", "二塔是无敌的", "晚上防御塔会回血", "打塔只能用技能"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Structures_BackdoorProtection_Desc', '除了一塔外所有建筑都拥有特殊被动技能，被称为偷塔保护。在周围没有敌方小兵时，这个技能会减少受到的伤害，并且使防御塔回复生命。')}」（对塔来说「敌方小兵」就是你的小兵。）推塔要带兵线。"),
        dict(q="站在低处的河道里，能看到高坡上的敌人吗？",
             opts=["能，视野不受地形影响", "一般看不到，视野会被高地挡住", "只有晚上看不到", "只有远程英雄看得到"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Map_Vision_FogOfWar_Desc', '视野可以被树木和高地势地形阻挡。')}」除非高坡上有自己的视野（比如插了眼），或者有飞行视野：「{L('DOTA_Glossary_Map_Vision_FlyingVision_Desc', '特定单位或技能提供飞行视野，不会被高地势的地形阻挡。')}」"),
        dict(q="辅助常说的「堆野」（囤野）是什么意思？",
             opts=["把野怪全部杀光", "在野怪整分钟刷新时把它们引出营地，让营地再刷出一组，攒多了一起打", "在野怪营地插眼", "把野怪带去对面塔下"], a=1,
             why=f"加载提示：「{L('dota_tip_intermediate_4', '中立生物在第1分钟时产生，每到整分钟时刷新。')}」「{L('dota_tip_intermediate_21', '如果在整分钟野怪刷新时将原来的野怪引走，那么就会产生一组新的野怪。这就是“堆野”')}」。"),
        dict(q="在对面防御塔下面，塔开始打你了。怎样让它换个目标？",
             opts=["对自己的小兵下一个攻击指令", "原地不动", "攻击防御塔", "打开商店"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_Advanced_TowerAggro_Desc', '英雄可以通过对一个友方单位下达攻击指令来摆脱防御塔的仇恨。如果有一个友方单位离防御塔更近，那么防御塔就会开始攻击该单位。')}」加载提示：「{L('dota_tip_intermediate_11', '防御塔开始攻击你的时候，马上做出攻击友方小兵的操作后防御塔就会重新选择攻击目标。')}」"),

        # ---- 七、分工和配合
        dict(sec=G, q="常说的 1～5 号位，号码代表什么？",
             opts=["选英雄的先后顺序", "打钱（补刀）的优先级：1 号位最高，5 号位最低", "出生点的位置", "段位高低"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Teamwork_Terminology_Position15_Desc', '若两名玩家都在小兵附近可以补刀打钱时，1号位的补刀优先级最高，5号位最低。')}」"),
        dict(q="辅助（4、5 号位）主要干什么？",
             opts=["抢补刀，把装备做到最好", "做视野、控制敌人、保护和治疗队友，不太需要钱", "只负责买信使", "一直待在泉水里"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Teamwork_Terminology_Support_Desc', '辅助的目标是支持队伍内其他成员，手段有治疗或对队友提供加成状态，控制敌人，提供视野，或创造安全空间和逃生通道。一般辅助不需要打很多钱就能发挥作用。')}」"),
        dict(q="对线期，兵线停在哪里对自己最安全？",
             opts=["靠近自己的防御塔", "靠近对面的防御塔", "正好在河道", "在哪都一样"], a=0,
             why=f"游戏内百科：「{L('DOTA_Glossary_Teamwork_LaneEquilibrium_3', '让兵线始终靠近己方防御塔能使自己更为安全。')}」兵线越往前推，被抓的风险越大。"),
        dict(q="小地图上对面 5 个人突然全都不见了，最可能在干什么？",
             opts=["都掉线了", "可能在打肉山，或者准备埋伏你们", "都回家买东西了，可以放心推进", "在挂机"], a=1,
             why=f"加载提示：「{L('dota_tip_intermediate_62', '如果所有敌人都从小地图上消失了，那么他们可能在打肉山，也有可能在准备一场伏击。')}」这时别一个人往前走。"),
        dict(q="「买活」是什么？",
             opts=["免费复活一次", "花钱跳过复活时间，马上复活（有冷却，后期要记得留钱）", "让队友把你拉起来", "买一个不朽之守护"], a=1,
             why=f"游戏内百科：「{L('DOTA_Glossary_Death_Buyback', '跳过复活时间，花费金钱马上复活。')}」「{L('DOTA_Glossary_Death_Buyback', '买活具有')}……分钟的冷却时间」。加载提示：「{L('dota_tip_intermediate_58', '到了游戏后期一定要记得为买活存钱。')}」"),
    ]
    assert len(Q) == 50, len(Q)
    for x in Q:     # 解析里不许按字母指别的选项（答案位置会打散）
        assert not re.search(r"(?<![A-Za-z])[ABCD] ?(是|选项)", x["why"]), x["why"]

    # 正确答案位置打散（固定种子，每次生成一样），其余选项保持原来的先后；keep 的题选项本来有顺序（方位、等级），不动，
    # 其余题补齐，让 A / B / C / D 各 12～13 道
    rng = random.Random(4250)
    kept = collections.Counter(x["a"] for x in Q if x.get("keep"))
    slots = [j for j in range(4) for _ in range(max(0, (len(Q) + 3 - j) // 4 - kept[j]))]
    slots = slots[:sum(1 for x in Q if not x.get("keep"))]
    rng.shuffle(slots)
    it = iter(slots)
    for x in Q:
        assert len(x["opts"]) == 4 and len(set(x["opts"])) == 4, x["q"]
        s = x["a"] if x.pop("keep", False) else next(it)
        right = x["opts"][x["a"]]
        rest = [o for j, o in enumerate(x["opts"]) if j != x["a"]]
        x["opts"] = rest[:s] + [right] + rest[s:]
        x["a"] = s
        x["icons"] = [dict(c=f"it-{k}", t=iname(k)) for k in x.pop("items", [])] + \
                     [dict(c=f"he-{k}", t=hname(k)) for k in x.pop("heroes", [])]
    print("答案分布：", collections.Counter(LETTERS[x["a"]] for x in Q))

    keys = {i["c"] for x in Q for i in x["icons"]}
    css = icon_css(keys, {h.key: h.id for h in K.heroes.values()})
    patch = raw.get("patch")
    out = DATA_DIR / "mockups"
    out.mkdir(parents=True, exist_ok=True)
    page = PAGE.read_text(encoding="utf-8")
    data = dict(patch=patch, qs=Q)
    page = page.replace("/*ICONS*/", css).replace("/*DATA*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    p = out / f"{patch}-新手综合测验.html"
    p.write_text(page, encoding="utf-8", newline="\n")
    print(p, len(page.encode("utf-8")) // 1024, "KB")

    pts = 100 // len(Q)
    head = f"Dota 2 新手综合测验（{patch}）· {len(Q)} 道单选，每题 {pts} 分，满分 100，闭卷\n"
    blocks = []
    for i, x in enumerate(Q, 1):
        b = (f"【{x['sec']}】\n\n" if x.get("sec") else "") + f"{i}. {x['q']}\n" + "\n".join(f"   {LETTERS[j]}. {o}" for j, o in enumerate(x["opts"]))
        blocks.append(b)
    (out / f"{patch}-新手综合测验-题目.txt").write_text(head + "\n" + "\n\n".join(blocks) + "\n", encoding="utf-8", newline="\n")
    atxt = f"Dota 2 新手综合测验（{patch}）答案\n\n" + "\n\n".join(f"{i}. {LETTERS[x['a']]}（{x['opts'][x['a']]}）\n   {x['why']}" for i, x in enumerate(Q, 1)) + "\n"
    (out / f"{patch}-新手综合测验-答案.txt").write_text(atxt, encoding="utf-8", newline="\n")
    print("答案：", " ".join(f"{i}{LETTERS[x['a']]}" for i, x in enumerate(Q, 1)))


def icon_css(keys, hero_ids):
    """物品图标 data/items/<key>.png、英雄横图 data/portraits/<id>.png，压成小 JPEG 内嵌"""
    css = []
    for c in sorted(keys):
        kind, k = c.split("-", 1)
        p = DATA_DIR / "items" / f"{k}.png" if kind == "it" else DATA_DIR / "portraits" / f"{hero_ids[k]}.png"
        if not p.exists():
            print("缺图标", p)
            continue
        im = Image.open(p).convert("RGB").resize((88, 64) if kind == "it" else (112, 63), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        css.append(f".{c}{{background-image:url(data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()})}}")
    return "\n".join(css)


if __name__ == "__main__":
    main()
