"""知识库：文本整理、标签抽取、规则加载。不联网；有本地知识库时再抽查几条真实数据。"""
import tempfile
import unittest
from pathlib import Path

from dota_assistant import kb


class FillTest(unittest.TestCase):
    def test_upgrade_only_values(self):
        ab = {"name": "bex_howling_mass", "name_loc": "神嚎之沌", "desc_loc": "%threshold%",
              "shard_loc": "每失去%threshold%点护盾", "scepter_loc": "%threshold%/%base%",
              "special_values": [{"name": "threshold", "values_float": [0], "values_shard": [300],
                                  "values_scepter": [50]}, {"name": "base", "values_float": [10], "values_scepter": [5]}]}
        e = kb._entry(ab, False)
        self.assertEqual((e.text, e.shard, e.scepter), ("0", "每失去300点护盾", "50/10"))

    def test_placeholders_and_html(self):
        ab = {"special_values": [{"name": "chance", "values_float": [30, 35, 40]},
                                 {"name": "radius", "values_float": [300]}],
              "durations": [1.5, 1.5]}
        text = kb.fill("<h1>被动</h1>%chance%%% 几率，%radius% 范围，持续%abilityduration%秒，%unknown%", ab)
        self.assertEqual(text, "【被动】30/35/40% 几率，300 范围，持续1.5秒，[unknown]")


class TagTest(unittest.TestCase):
    def test_break_applied_vs_vulnerable(self):
        self.assertIn("施加破坏", kb.tag_sentences("末日对敌人施加破坏效果。"))
        tags = kb.tag_sentences("破坏会使被动魔法抗性失效。")
        self.assertNotIn("施加破坏", tags)
        self.assertIn("怕破坏", tags)

    def test_true_strike_and_evasion(self):
        tags = kb.tag_sentences("射手天赋的触发效果拥有克敌机先。")
        self.assertIn("克敌机先", tags)
        self.assertNotIn("提供闪避", kb.tag_sentences("每次攻击均有80%几率无视闪避。"))
        self.assertIn("无视闪避", kb.tag_sentences("每次攻击均有80%几率无视闪避。"))

    def test_debuff_immunity_wordings(self):
        # 2026-10-23：噬魂鬼狂暴写的是「变成减益免疫」，以前只认「获得…免疫」，漏了
        for s in ("进入狂暴状态，变成减益免疫，提升魔法抗性和移动速度。", "使主宰获得减益免疫状态。", "哈斯卡在跳跃过程中为减益免疫。"):
            self.assertIn("提供技能免疫", kb.tag_sentences(s), s)
        for s in ("3级苍龙：攻击获得无视减益免疫的移动速度和攻击速度降低效果。", "对减益免疫单位有效。",
                  "幻象为减益免疫状态。", "持续施法期间其他附近友方单位变为减益免疫状态。"):
            self.assertNotIn("提供技能免疫", kb.tag_sentences(s), s)

    def test_invisibility_means_self_invis(self):
        self.assertIn("隐身", kb.tag_sentences("司夜刺客进入隐身状态并获得移动速度加成。"))
        for sent in ("不能伤害隐身单位。", "不能作用于减益免疫或隐身单位。", "阻止英雄进入隐身状态。"):
            self.assertNotIn("隐身", kb.tag_sentences(sent), sent)

    def test_notes_only_count_for_whitelisted_tags(self):
        e = kb.Entry("测试", "x", text="造成伤害。", notes=["肉钩能击中隐身单位。", "被沉默时不会打断。", "拥有克敌机先效果。"])
        tags = e.tags()
        self.assertIn("克敌机先", tags)
        self.assertNotIn("沉默", tags)

    def test_silence_not_from_hero_name(self):
        self.assertNotIn("沉默", kb.tag_sentences("沉默术士用他的智慧强化刀刃。"))
        self.assertIn("沉默", kb.tag_sentences("沉默术士停止一切声音，阻止地图上所有敌方英雄和单位施法。"))

    def test_dispel_type_line_is_not_a_dispel(self):
        self.assertNotIn("驱散", kb.tag_sentences("驱散类型：弱驱散"))
        self.assertIn("不可驱散", kb.tag_sentences("破坏的负面效果不能被驱散。"))


class RulesTest(unittest.TestCase):
    def test_load(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rules.toml"
            p.write_text('[[rule]]\nhero = "卓尔游侠"\nitem = "金箍棒"\ntext = "低优先级"\nsource = "玩家原话"\n',
                         encoding="utf-8")
            r = kb.load_rules(p)
            self.assertEqual((r[0].hero, r[0].item, r[0].source), ("卓尔游侠", "金箍棒", "玩家原话"))

    def test_repo_rules_parse(self):
        for r in kb.load_rules():
            self.assertTrue(r.text and r.source in ("玩家原话", "实现假设"), r)


class MistakesTest(unittest.TestCase):
    def test_add_then_load(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "mistakes.toml"
            p.write_text("# 注释\n", encoding="utf-8")
            kb.add_mistake(kb.Mistake('说"没有"破坏\n第二行', "有", hero="司夜刺客", who="开发助手"), p)
            kb.add_mistake(kb.Mistake("错", "对", item="金箍棒"), p)
            ms = kb.load_mistakes(p)
            self.assertEqual(ms[0].wrong, '说"没有"破坏\n第二行')          # 引号、换行转义后能读回
            self.assertEqual((ms[0].hero, ms[0].who, ms[0].item), ("司夜刺客", "开发助手", ""))
            self.assertEqual(ms[1].item, "金箍棒")

    def test_repo_mistakes_parse(self):
        for m in kb.load_mistakes():
            self.assertTrue(m.wrong and m.right and m.who in ("打法页 AI", "开发助手"), m)


@unittest.skipUnless((kb.KB_DIR / "kb.json").exists(), "没有本地知识库，先 kb update")
class RealDataTest(unittest.TestCase):
    """抽查几条官方数据，版本更新后如果挂了，先看是机制真改了还是抽取规则坏了"""

    @classmethod
    def setUpClass(cls):
        cls.base = kb.KnowledgeBase.load()

    def hero(self, name):
        return next(h for h in self.base.heroes.values() if h.name == name)

    def test_drow_marksmanship_true_strike(self):
        self.assertIn("克敌机先", self.hero("卓尔游侠").tags())

    def test_no_fake_invisibility(self):
        # 2026-10-22 修过的误判：这几个技能只是说明里提到「隐身单位」
        for name in ("露娜", "灰烬之灵", "沉默术士", "帕吉"):
            self.assertNotIn("隐身", self.hero(name).tags(), name)
        self.assertIn("隐身", self.hero("司夜刺客").tags())

    def test_item_lookup_and_tags(self):
        self.assertEqual(self.base.item("BKB").name, "黑皇杖")
        self.assertIn("提供技能免疫", self.base.item("BKB").tags())
        self.assertIn("无视闪避", self.base.item("MKB").tags())
        self.assertIn("施加破坏", self.base.item("白银之锋").tags())
        self.assertIn("抵挡 / 反馈指向技能", self.base.item("林肯").tags())

    def test_mistakes_still_hold(self):
        """误判里写了 has_tag 的，正确说法依赖的标签还在；挂了说明版本改了机制，那条误判要重新核对"""
        for m in kb.load_mistakes():
            if m.has_tag:
                tags = self.hero(m.hero).tags() if m.hero else self.base.item(m.item).tags()
                self.assertIn(m.has_tag, tags, m)

    def test_mistakes_rendered(self):
        m = kb.Mistake("司夜刺客没有破坏", "复仇施加破坏", hero="司夜刺客")
        text = kb.render_hero(self.hero("司夜刺客"), [], self.base.patch, [m])
        self.assertIn("✗ 司夜刺客没有破坏", text)
        self.assertNotIn("常见误判", kb.render_hero(self.hero("卓尔游侠"), [], self.base.patch, [m]))
        self.assertIn("误判：", kb.hero_brief(self.hero("司夜刺客"), [], [m]))

    def test_talents_have_values(self):
        missing = [(h.name, t) for h in self.base.heroes.values() for _, a, b in h.talents for t in (a, b) if "?" in t]
        self.assertLess(len(missing), 10, missing)


if __name__ == "__main__":
    unittest.main()
