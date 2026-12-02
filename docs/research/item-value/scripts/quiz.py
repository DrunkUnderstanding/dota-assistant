"""给 Dota 2 新手群友做的装备小测：25 道单选（开卷，每题附道具在游戏里的说明），题目里的数字都从本地知识库现取（跟着版本走）。

    python -X utf8 docs/research/item-value/scripts/quiz.py

先跑过 build.py（要用它算好的 data/research/item-value/item_value.json）。
合成配方取游戏文件 scripts/npc/items.txt（本机没装游戏，从 SteamDatabase 的 GameTracking-Dota2 镜像下载，缓存到
data/research/item-value/items.txt；加 --refresh 重新下载），每个用到的配方都核对「零件 + 卷轴 = 知识库售价」。
输出 data/mockups/<版本>-装备小测.html（单文件，做完点「交卷」出分数和解析）、<版本>-装备小测-题目.txt（贴群里用）、<版本>-装备小测-答案.txt。
机制题的解析都引用知识库里的官方原文（kb item 能查到的那句），脚本会核对原文还在。
"""
import base64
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
OUT = DATA_DIR / "research" / "item-value"
ITEMS_URL = "https://raw.githubusercontent.com/SteamDatabase/GameTracking-Dota2/master/game/dota/pak01_dir/scripts/npc/items.txt"
LETTERS = "ABCD"


def load_recipes(refresh):
    """{物品: [(零件列表, 卷轴价)]}，键都不带 item_ 前缀；同一物品可能有几种配方（动力鞋）"""
    p = OUT / "items.txt"
    if refresh or not p.exists():
        r = requests.get(ITEMS_URL, timeout=60)
        r.raise_for_status()
        OUT.mkdir(parents=True, exist_ok=True)
        p.write_text(r.text, encoding="utf-8", newline="\n")
    parts = re.split(r'\n\t"(item_[a-z0-9_]+)"\s*\n\t\{', p.read_text(encoding="utf-8"))
    out = {}
    for i in range(1, len(parts), 2):
        name, body = parts[i], parts[i + 1]
        if not name.startswith("item_recipe_"):
            continue
        m = re.search(r'"ItemCost"\s+"(\d+)"', body)
        reqs = re.findall(r'"\d\d"\s+"([^"]+)"', body.split('"ItemRequirements"', 1)[-1])
        out[name[len("item_recipe_"):]] = [([c.strip().rstrip("*")[5:] for c in r.split(";") if c.strip()], int(m.group(1)) if m else 0) for r in reqs]
    return out


def main():
    kbdata = json.loads((DATA_DIR / "kb" / "kb.json").read_text(encoding="utf-8"))
    val = json.loads((OUT / "item_value.json").read_text(encoding="utf-8"))
    recipes = load_recipes("--refresh" in sys.argv)
    by = {x["name"][5:]: x for x in kbdata["items"]}
    rows = {x["k"]: x for c in val["cats"] for x in c["items"]}
    K = kb.KnowledgeBase.load()

    def sv(k, name):
        for s in by[k]["special_values"]:
            if s["name"] == name:
                return s["values_float"][0]
        raise KeyError(f"{k}.{name}")

    def cost(k):
        return by[k]["item_cost"]

    def n(k):
        return by[k]["name_loc"]

    def pct(k, who):          # who: 0 力 1 敏 2 智 3 全才
        return round(rows[k]["r"][who] / rows[k]["c"] * 100)

    def has(k, text):         # 解析里引用的原文必须真在知识库里（和 kb item 显示的一样，占位符已换成数值）
        assert text in K.item(n(k)).full_text(), f"{n(k)} 的原文里没有「{text}」，版本变了，题要改"
        return text

    def recipe(k, i=0):
        comps, scroll = recipes[k][i]
        assert sum(cost(c) for c in comps) + scroll == cost(k), f"{n(k)} 的配方和售价对不上，游戏文件可能比知识库新 / 旧"
        return comps, scroll

    def same_recipe(k, comps):
        return sorted(recipe(k)[0]) == sorted(comps)

    hat = cost("fluffy_hat") / sv("fluffy_hat", "bonus_health")
    glove = cost("gauntlets") / sv("gauntlets", "bonus_strength")
    gl = cost("gloves") / sv("gloves", "bonus_attack_speed")
    belt = cost("belt_of_strength") / sv("belt_of_strength", "bonus_strength")
    axe = cost("ogre_axe") / sv("ogre_axe", "bonus_strength")
    vit = cost("vitality_booster") / sv("vitality_booster", "bonus_health")
    wand_stats = 3 * sv("magic_wand", "bonus_all_stats") * glove
    sip_h, sip_m = sv("bottle", "health_restore"), sv("bottle", "mana_restore")
    wb_as = sv("wraith_band", "bonus_attack_speed")

    # 合成题要用的配方，先核对
    assert same_recipe("wraith_band", ["circlet", "slippers"])
    wb_scroll = recipe("wraith_band")[1]
    assert same_recipe("phase_boots", ["boots", "chainmail", "blades_of_attack"])
    assert same_recipe("black_king_bar", ["mithril_hammer", "ogre_axe"])
    bkb_scroll = recipe("black_king_bar")[1]
    assert same_recipe("magic_wand", ["magic_stick", "branches", "branches"])
    wand_scroll = recipe("magic_wand")[1]
    assert same_recipe("mekansm", ["headdress", "chainmail"])
    mek_scroll = recipe("mekansm")[1]
    treads_alt = {c for comps, _ in recipes["power_treads"] for c in comps} - {"boots", "gloves"}
    assert treads_alt == {"belt_of_strength", "boots_of_elves", "robe"}, treads_alt
    for i in range(len(recipes["power_treads"])):
        recipe("power_treads", i)

    A, B, C, D = "装备值多少钱", "物品合成", "常用道具怎么用", "怎么看装备价值"
    Q = [
        # ---- 一、装备值多少钱
        dict(sec=A, cards=["fluffy_hat"], q=f"毛毛帽 {cost('fluffy_hat')} 金，加 {sv('fluffy_hat', 'bonus_health'):g} 点生命值。按它算，1 点生命值值多少金？",
             opts=["0.5 金", f"{hat:g} 金", "4 金", "10 金"], a=1,
             why=f"{cost('fluffy_hat')} ÷ {sv('fluffy_hat', 'bonus_health'):g} = {hat:g} 金 / 点。算装备值多少钱，就是用这种「最便宜的单项基础装」给每项属性定价。"),
        dict(cards=["fluffy_hat", "vitality_booster"], q="想买生命值，哪件基础装每点生命最便宜？",
             opts=["活力之球", "毛毛帽", "两个一样", "都不如直接堆力量"], a=1,
             why=f"毛毛帽 {cost('fluffy_hat')} ÷ {sv('fluffy_hat', 'bonus_health'):g} = {hat:g} 金 / 点，活力之球 {cost('vitality_booster')} ÷ {sv('vitality_booster', 'bonus_health'):g} = {vit:g} 金 / 点。越大的散件，每点属性往往越贵。"),
        dict(cards=["gauntlets", "belt_of_strength", "ogre_axe"], q="同样是加力量，哪件每点力量最便宜？",
             opts=["食人魔之斧", "力量腰带", "力量手套", "三件一样"], a=2,
             why=f"力量手套 {glove:.1f}、力量腰带 {belt:.0f}、食人魔之斧 {axe:.0f} 金 / 点。小件便宜，但占格子。"),
        dict(cards=["bracer"], minis=["fluffy_hat"], q=f"护腕的 +{sv('bracer', 'bonus_health'):g} 生命值，按毛毛帽的价格算值多少金？",
             opts=["50 金", f"{sv('bracer', 'bonus_health') * hat:g} 金", "250 金", "505 金"], a=1,
             why=f"{sv('bracer', 'bonus_health'):g} 点 × {hat:g} 金 = {sv('bracer', 'bonus_health') * hat:g} 金。把每项属性都这么折完加起来，就是一件装备的「价值」。"),
        dict(cards=["wraith_band"], minis=["gloves"], q=f"怨灵系带的 +{wb_as:g} 攻击速度，按加速手套的价格算值多少金？",
             opts=[f"{wb_as:g} 金", f"{wb_as * gl:g} 金", f"{cost('gloves')} 金", f"{cost('wraith_band')} 金"], a=1,
             why=f"加速手套 {cost('gloves')} ÷ {sv('gloves', 'bonus_attack_speed'):g} = {gl:g} 金 / 点，{wb_as:g} × {gl:g} = {wb_as * gl:g} 金。光这一项就快值系带售价的一半了。"),
        dict(cards=["bracer", "wraith_band", "null_talisman"], q="敏捷英雄（主属性是敏捷）出哪件小件最划算？",
             opts=["护腕", "怨灵系带", "空灵挂件", "三件一样"], a=1,
             why=f"系带加的是 +5 敏捷，正好是主属性；主属性每点还多给 1 点攻击。按算法，敏捷英雄用系带值售价的 {pct('wraith_band', 1)}%、挂件 {pct('null_talisman', 1)}%、护腕 {pct('bracer', 1)}%。"),
        dict(cards=["circlet"], minis=["gauntlets"], q=f"圆环 {cost('circlet')} 金 +{sv('circlet', 'bonus_all_stats'):g} 全属性（力量、敏捷、智力各 +{sv('circlet', 'bonus_all_stats'):g}）。按力量手套 {glove:.1f} 金 / 点算，它值售价的多少？",
             opts=["约 50%", "约 100%", f"约 {round(6 * glove / cost('circlet') * 100)}%", "约 400%"], a=2,
             why=f"共 6 点属性 × {glove:.1f} = {6 * glove:.0f} 金，{6 * glove:.0f} ÷ {cost('circlet')} ≈ {round(6 * glove / cost('circlet') * 100)}%。全属性小件非常划算，缺点是占格子。"),
        dict(cards=["magic_wand"], minis=["gauntlets"], q=f"魔杖 +{sv('magic_wand', 'bonus_all_stats'):g} 全属性，按力量手套算值多少金？（魔杖卖 {cost('magic_wand')} 金）",
             opts=["140 金", f"{wand_stats:.0f} 金", "460 金", "900 金"], a=1,
             why=f"+3 全属性 = 9 点属性，9 × {glove:.1f} = {wand_stats:.0f} 金，几乎就是售价。主动只多花了约 {cost('magic_wand') - wand_stats:.0f} 金，对面放几个技能就赚回来了。"),

        # ---- 二、物品合成
        dict(sec=B, cards=["wraith_band"], minis=["slippers", "circlet", "boots_of_elves", "crown", "branches"],
             q="怨灵系带（+5 敏捷 +2 力量 +2 智力）由什么合成？看下面零件的属性凑一凑。",
             opts=["精灵布带 + 圆环", "敏捷便鞋 + 铁树枝干 ×2", f"敏捷便鞋 + 圆环 + 卷轴（{wb_scroll} 金）", "敏捷便鞋 + 王冠"], a=2,
             why=f"敏捷便鞋 +3 敏捷，圆环 +2 全属性，加起来正好 +5 敏 +2 力 +2 智；{cost('slippers')} + {cost('circlet')} + 卷轴 {wb_scroll} = {cost('wraith_band')} 金。攻速和护甲是合成以后额外送的。护腕把便鞋换成力量手套、空灵挂件换成智力斗篷。"),
        dict(cards=["phase_boots"], minis=["boots", "chainmail", "blades_of_attack", "gloves", "belt_of_strength", "wind_lace", "ring_of_regen"],
             q="相位鞋（+15 攻击力 +4 护甲 + 移速）由哪三件合成？",
             opts=["速度之靴 + 锁子甲 + 攻击之爪", "速度之靴 + 加速手套 + 力量腰带", "速度之靴 + 风灵之纹 + 回复戒指", "速度之靴 + 攻击之爪 + 加速手套"], a=0,
             why=f"移速来自速度之靴，+4 护甲来自锁子甲，攻击力来自攻击之爪；{cost('boots')} + {cost('chainmail')} + {cost('blades_of_attack')} = {cost('phase_boots')} 金，不用卷轴（合成后攻击力比攻击之爪多）。「速度之靴 + 加速手套 + 力量腰带」是动力鞋，「速度之靴 + 风灵之纹 + 回复戒指」是静谧之鞋。"),
        dict(cards=["black_king_bar"], minis=["mithril_hammer", "ogre_axe", "claymore", "belt_of_strength", "broadsword"],
             q="黑皇杖（+10 力量 +24 攻击力）由什么合成？",
             opts=["大剑 + 力量腰带 + 卷轴", "阔剑 + 食人魔之斧 + 卷轴", "秘银锤 + 食人魔之斧 + 卷轴", "秘银锤 + 力量腰带 + 卷轴"], a=2,
             why=f"秘银锤 +24 攻击力、食人魔之斧 +10 力量，和黑皇杖的属性一模一样；{cost('mithril_hammer')} + {cost('ogre_axe')} + 卷轴 {bkb_scroll} = {cost('black_king_bar')} 金。卷轴这么贵，买的就是它的主动。"),
        dict(cards=["magic_wand"], minis=["magic_stick", "branches", "circlet", "crown"],
             q=f"魔杖 {cost('magic_wand')} 金，用魔棒（{cost('magic_stick')} 金）升级。还要再买什么？（看价格算）",
             opts=[f"铁树枝干 ×2 + 卷轴（{wand_scroll} 金）", f"圆环 + 卷轴（{wand_scroll} 金）", "王冠", "铁树枝干 ×3"], a=0,
             why=f"{cost('magic_wand')} − {cost('magic_stick')} = {cost('magic_wand') - cost('magic_stick')}，正好是 2 × {cost('branches')} + {wand_scroll}。出门买的两根铁树枝干，后面能直接合进魔杖，不浪费。"),
        dict(cards=["mekansm"], minis=["headdress", "chainmail"],
             q=f"梅肯斯姆 {cost('mekansm')} 金 = 恢复头巾（{cost('headdress')} 金）+ 锁子甲（{cost('chainmail')} 金）+ 卷轴。卷轴要多少钱？",
             opts=["350 金", f"{mek_scroll} 金", "1050 金", f"{cost('mekansm') - cost('chainmail')} 金"], a=1,
             why=f"{cost('mekansm')} − {cost('headdress')} − {cost('chainmail')} = {mek_scroll} 金。合成价 = 零件价加起来 + 卷轴价，算卷轴就用售价减零件。"),
        dict(cards=["power_treads"], minis=["belt_of_strength", "boots_of_elves", "robe", "gauntlets", "crown"],
             q="动力鞋的零件是速度之靴 + 加速手套 + 力量腰带。其中力量腰带还能换成什么？",
             opts=["精灵布带或法师长袍", "只能用力量腰带", "力量手套", "王冠"], a=0,
             why=f"官方原文：「{has('power_treads', '动力鞋可以使用力量腰带、精灵布带或法师长袍合成。')}」三件都是 450 金，手上有哪件就用哪件。"),

        # ---- 三、常用道具怎么用
        dict(sec=C, cards=["magic_stick", "magic_wand"], q="魔棒和魔杖最多能存几点充能？",
             opts=[f"都是 {sv('magic_wand', 'max_charges'):g}", f"魔棒 {sv('magic_stick', 'max_charges'):g}，魔杖 {sv('magic_wand', 'max_charges'):g}", "魔棒 5，魔杖 10", "没有上限"], a=1,
             why=f"原文里魔棒「最多{sv('magic_stick', 'max_charges'):g}点能量」、魔杖「最多{sv('magic_wand', 'max_charges'):g}点能量」。所以魔棒尽早合成魔杖更划算。"),
        dict(cards=["magic_wand"], q="魔杖什么时候会自动充能？",
             opts=["每 10 秒自动加 1 点", "自己放技能的时候", "附近有可见的敌人放技能的时候", "补刀的时候"], a=2,
             why=f"官方原文：「{has('magic_wand', '1200范围内的可见敌人使用技能后就会获得点数。')}」对面越爱放技能，魔杖越值钱。"),
        dict(cards=["bottle"], q="魔瓶每喝一口回复多少？",
             opts=[f"{sip_h:g} 生命 + {sip_m:g} 魔法", "200 生命", "100 生命 + 100 魔法", "回满"], a=0,
             why=f"官方原文：「每次使用都能在{sv('bottle', 'restore_time'):g}秒内恢复{sip_h:g}点生命与{sip_m:g}点魔法。」满瓶 {sv('bottle', 'max_charges'):g} 口。"),
        dict(cards=["bottle"], q="魔瓶喝空了，怎么重新灌满？",
             opts=["每分钟自动回 1 口", "靠近己方泉水，或者用掉存在瓶里的神符", "打野怪", "买一瓶治疗药膏合进去"], a=1,
             why=f"官方原文：「{has('bottle', '魔瓶在靠近友方泉水时会被灌满')}」「{has('bottle', '使用储存的神符后魔瓶将会被灌满')}」。魔瓶的价值主要看能不能稳定抢神符。"),
        dict(cards=["bottle"], q="神符存进魔瓶以后，多久不用会自动激活？",
             opts=["30 秒", f"{sv('bottle', 'rune_expire_time'):g} 秒", "3 分钟", "永远不会"], a=1,
             why=f"官方原文：「右键点击神符可以将其存入魔瓶内留作备用，{sv('bottle', 'rune_expire_time'):g}秒后神符未被使用将会自动激活。」"),
        dict(cards=["flask", "bottle"], q="正在用治疗药膏 / 魔瓶回血时，被敌方英雄打了一下，会怎样？",
             opts=["没影响", "回复效果被打断", "回复变成两倍", "药膏退钱"], a=1,
             why=f"治疗药膏原文：「{has('flask', '受到敌方英雄或肉山攻击时效果会被驱散。')}」魔瓶原文：「{has('bottle', '受到来自敌方英雄或肉山的攻击会失去恢复效果。')}」所以要躲开以后再喝。"),
        dict(cards=["tango"], q=f"树之祭祀（{cost('tango')} 金）能用几次？",
             opts=["1 次", "2 次", f"{sv('tango', 'tooltip_charges'):g} 次", "5 次"], a=2,
             why=f"官方原文：「{has('tango', '可以使用3次。对友方英雄使用可以分给他一次使用机会。')}」每次 {sv('tango', 'health_regen'):g} 点 / 秒、持续 {sv('tango', 'buff_duration'):g} 秒；吃铁树枝干种的小树恢复时间加倍。"),
        dict(cards=["tranquil_boots"], q="静谧之鞋的移速和回血加成，什么情况下会变少？",
             opts=["晚上", "主动攻击英雄，或者被任何单位攻击", "离开己方野区", "放技能"], a=1,
             why=f"官方原文：「{has('tranquil_boots', '只要主动攻击英雄或受到任何单位的攻击')}……持续{sv('tranquil_boots', 'break_time'):g}秒。」不打架的时候它是全商店最划算的鞋，一打架就缩水。"),
        dict(cards=["power_treads", "phase_boots"], q="动力鞋的主动是什么？",
             opts=["加移速、穿越单位", "在力量 / 敏捷 / 智力之间切换那 +10 属性", "回血回蓝", "隐身"], a=1,
             why=f"官方原文：「{has('power_treads', '将附加属性在力量，敏捷以及智力三者间切换')}，选择+10点力量，+10点敏捷或+10点智力。」加移速穿越单位的是相位鞋。"),

        # ---- 四、怎么看装备价值
        dict(sec=D, cards=["black_king_bar"], q=f"黑皇杖只看属性（+10 力量 +24 攻击），只值售价的 {pct('black_king_bar', 1)}%～{pct('black_king_bar', 0)}%。这说明什么？",
             opts=["黑皇杖是坑，别买", "买它主要是为了主动（减益免疫、魔法抗性），属性只是附带的", "算错了", "只有力量英雄能买"], a=1,
             why="性价比只算面板属性。跳刀、黑皇杖这类装备价值几乎全在技能上，白板低不等于没用，很多局它是最该出的那件。"),
        dict(cards=["headdress"], q=f"恢复头巾光算自己身上那份，只值售价的 {pct('headdress', 0)}%。它真正的价值在哪？",
             opts=["卖掉回钱", "光环给附近所有友方英雄加回血，站在一起的人越多越值", "合成以后才有用", "没价值"], a=1,
             why=f"官方原文：「{has('headdress', '提升友方玩家单位2点/秒生命恢复。')}」作用范围 1200。光环装备要乘上覆盖的人数来看。"),
    ]
    assert len(Q) == 25
    for x in Q:     # 解析里不许按字母指别的选项（答案位置会打散）
        assert not re.search(r"(?<![A-Za-z])[ABCD] 是", x["why"]), x["why"]

    # 正确答案位置打散（固定种子，每次生成一样），其余选项保持原来的先后
    rng = random.Random(742)
    slots = [0, 1, 2, 3] * 6 + [rng.randrange(4)]
    rng.shuffle(slots)
    for x, s in zip(Q, slots):
        right = x["opts"][x["a"]]
        rest = [o for j, o in enumerate(x["opts"]) if j != x["a"]]
        x["opts"] = rest[:s] + [right] + rest[s:]
        x["a"] = s
        x.setdefault("minis", [])

    # 道具资料：和游戏里物品说明一样（价格、属性、效果、注释）；鞋的移速知识库不放进属性行，这里补上
    def card(k):
        e = K.item(n(k))
        stats = list(e.stats)
        try:
            ms_r, ms_m = sv(k, "bonus_movement_speed_ranged"), sv(k, "bonus_movement_speed_melee")
            stats.insert(0, f"+{ms_r:g} 移动速度（近战英雄 +{ms_m:g}）")
        except KeyError:
            pass
        return dict(n=e.name, c=e.cost, stats=stats, text=e.text.strip(), notes=list(e.notes))

    keys = sorted({k for x in Q for k in x["cards"] + x["minis"]})
    for x in Q:
        assert len(x["opts"]) == 4 and 0 <= x["a"] < 4, x["q"]
        assert len(set(x["opts"])) == 4, x["q"]
    cards = {k: card(k) for k in keys}
    patch = kbdata.get("patch")
    rule = dict(hat=hat, glove=round(glove, 1), gloves=gl)

    out = DATA_DIR / "mockups"
    out.mkdir(parents=True, exist_ok=True)
    page = PAGE.read_text(encoding="utf-8")
    data = dict(patch=patch, qs=Q, cards=cards, rule=rule)
    page = page.replace("/*ICONS*/", icon_css(keys)).replace("/*DATA*/null", json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    p = out / f"{patch}-装备小测.html"
    p.write_text(page, encoding="utf-8", newline="\n")
    print(p, len(page.encode("utf-8")) // 1024, "KB")

    def card_txt(k, full):
        c = cards[k]
        line = f"   · {c['n']}（{c['c']} 金）" + ("：" + "，".join(c["stats"]) if c["stats"] else "")
        if full and c["text"]:
            line += "\n     " + re.sub(r"\n+", " ", c["text"])
        if full and c["notes"]:
            line += "\n     " + " ".join(c["notes"])
        if not full and not c["stats"] and c["text"]:
            line += "：" + re.split(r"[。\n]", c["text"])[0]
        return line

    pts = 100 // len(Q)
    head = (f"Dota 2 装备小测（{patch}）· {len(Q)} 道单选，每题 {pts} 分，开卷\n"
            f"算钱规矩：每项属性按只加这一项、最便宜的基础装定价，例如生命按毛毛帽 {hat:g} 金 / 点、力量 / 敏捷 / 智力按力量手套 {glove:.1f} 金 / 点。\n"
            "合成规矩：合成出来的装备带着零件的属性，有的还要另买一张卷轴；合成完有时会多送一点属性或新效果。\n")
    blocks = []
    for i, x in enumerate(Q, 1):
        b = (f"【{x['sec']}】\n\n" if x.get("sec") else "") + f"{i}. {x['q']}\n" + "\n".join(f"   {LETTERS[j]}. {o}" for j, o in enumerate(x["opts"]))
        b += "\n   资料：\n" + "\n".join([card_txt(k, True) for k in x["cards"]] + [card_txt(k, False) for k in x["minis"]])
        blocks.append(b)
    (out / f"{patch}-装备小测-题目.txt").write_text(head + "\n" + "\n\n".join(blocks) + "\n", encoding="utf-8", newline="\n")
    atxt = f"Dota 2 装备小测（{patch}）答案\n\n" + "\n\n".join(f"{i}. {LETTERS[x['a']]}（{x['opts'][x['a']]}）\n   {x['why']}" for i, x in enumerate(Q, 1)) + "\n"
    (out / f"{patch}-装备小测-答案.txt").write_text(atxt, encoding="utf-8", newline="\n")
    print("答案：", " ".join(f"{i}{LETTERS[x['a']]}" for i, x in enumerate(Q, 1)))


def icon_css(keys):
    css = []
    for k in keys:
        p = DATA_DIR / "items" / f"{k}.png"
        if not p.exists():
            print("缺图标", p)
            continue
        im = Image.open(p).convert("RGB").resize((88, 64), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
        css.append(f".i-{k}{{background-image:url(data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode()})}}")
    return "\n".join(css)


if __name__ == "__main__":
    main()
