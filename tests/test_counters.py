"""英雄克制查询（domain/counters.py + webui 的 /api/counters）。人造统计 + 人造知识库，不联网、不读 data/。"""
import json
import types
import unittest
import urllib.error
import urllib.request

from dota_assistant import kb
from dota_assistant.app.webui import WebServer
from dota_assistant.core.heroes import Hero, HeroDB
from dota_assistant.domain import counters
from dota_assistant.domain.engine import Engine, pct

DB = HeroDB([Hero(1, "drow", "卓尔游侠", "Drow Ranger", (), "agi"), Hero(2, "pa", "幻影刺客", "Phantom Assassin", (), "agi"),
             Hero(3, "riki", "力丸", "Riki", (), "agi"), Hero(4, "new", "新英雄", "Newcomer", (), "all")])


def hero(hid: int, name: str, *abilities: kb.Entry) -> kb.HeroKB:
    return kb.HeroKB(hid, name, name, "远程", 600, list(abilities), [], [])


KB = types.SimpleNamespace(patch="7.42a", heroes={
    1: hero(1, "卓尔游侠", kb.Entry("射手天赋", "a", text="射手天赋的触发效果拥有克敌机先。")),
    2: hero(2, "幻影刺客", kb.Entry("飘忽不定", "c", text="提升闪避敌人攻击的技艺。")),
    # 力丸不在知识库里（当成刚出的新英雄）：有统计，没机制理由
})


def make_stats(pairs: dict) -> dict:
    """pairs = {(a, b): (局数, a 的胜场)}，反方向自动补上"""
    vs = {}
    for (a, b), (g, w) in pairs.items():
        vs[(a, b)], vs[(b, a)] = (g, w), (g, g - w)
    return {"matches": 12345, "days": 14, "patch": "7.42", "since": 1, "rank_min": 7, "rank_max": 8, "fetched_at": 1796201794,
            "vs": [[a, b, g, w] for (a, b), (g, w) in vs.items()], "syn": []}


# 卓尔打幻影刺客 6000 局赢 60%，其余对位五五开（局数多，免得这一对把双方自身胜率带偏）；新英雄局数太少（每对 100 局，不到 MIN_PAIR，总局数也不到 MIN_GAMES）
STATS = make_stats({(1, 2): (6000, 3600), (1, 3): (60000, 30000), (2, 3): (60000, 30000),
                    (4, 1): (100, 50), (4, 2): (100, 50), (4, 3): (100, 50)})


def service(stats=STATS, base=KB) -> counters.Service:
    return counters.Service(None, db=DB, stats_fn=lambda: stats, kb_fn=lambda: base)


class ServiceTest(unittest.TestCase):
    def test_index(self):
        ix = service().index()
        self.assertEqual([h["id"] for h in ix["heroes"]], [1, 2, 3])            # 新英雄局数不够，不列
        self.assertEqual((ix["patch"], ix["kb_patch"], ix["rank"], ix["matches"], ix["since"]),
                         ("7.42", "7.42a", "超凡入圣～冠绝一世", 12345, True))
        drow = ix["heroes"][0]
        self.assertIn("小黑", drow["aliases"])
        self.assertIn("PA", ix["heroes"][1]["aliases"])
        self.assertEqual((drow["name"], drow["en"], drow["attr"], drow["games"]), ("卓尔游侠", "Drow Ranger", "agi", 13220))
        self.assertGreater(drow["wr"], 50)

    def test_rows_same_as_engine(self):
        """对位优势就是选人推荐用的 Engine.advantage，一个数都不差"""
        eng = Engine(DB, STATS)
        rows = {r["id"]: r for r in service().hero(1)["rows"]}
        self.assertEqual(set(rows), {2, 3})                                     # 新英雄的对位不到 MIN_PAIR 局
        self.assertEqual(rows[2]["adv"], round(pct(eng.advantage(1, 2)), 2))
        self.assertGreater(rows[2]["adv"], 1)
        self.assertEqual((rows[2]["wr"], rows[2]["games"]), (60.0, 6000))
        self.assertEqual(rows[2]["ci"], 1.2)                                    # 1.96 × √(0.6 × 0.4 / 6000)
        self.assertGreater(rows[2]["z"], 2)
        back = {r["id"]: r for r in service().hero(2)["rows"]}[1]
        self.assertLess(back["adv"], -1)
        self.assertEqual(back["wr"], 40.0)

    def test_pairs_use_teammate_baseline_and_engine_shrinkage(self):
        # 1 自身胜率高于 50%，3 五五开。一起赢一半反而是负配合。
        stats = dict(STATS, syn=[[1, 2, 6000, 3600], [1, 3, 500, 250], [2, 3, 0, 0], [1, 4, 900, 600]])
        rows = service(stats, base=None).pairs()["pairs"]
        self.assertEqual([(r["a"], r["b"]) for r in rows], [(1, 2), (1, 3)])
        good, bad = rows
        self.assertEqual((good["games"], good["wr"], good["expected"], good["ci"]), (6000, 60, 50, 1.2))
        self.assertEqual(good["syn"], round(pct(Engine(DB, stats).synergy(2, 1)), 2))
        self.assertGreater(good["syn"], 0)
        self.assertGreater(bad["expected"], 50)
        self.assertLess(bad["syn"], 0)
        self.assertLess(abs(bad["z"]), 2)

    def test_rare_pairs_available_without_lowering_counter_minimum(self):
        stats = make_stats({(1, 2): (100, 60), (1, 3): (60000, 30000), (2, 3): (60000, 30000)})
        stats["syn"] = [[1, 2, 100, 60], [1, 3, 7, 6]]
        svc = service(stats)
        self.assertEqual([(r["games"], r["wr"]) for r in svc.pairs()["pairs"]], [(100, 60), (7, 85.7)])
        self.assertEqual([r["id"] for r in svc.hero(1)["rows"]], [3])

    def test_pairs_reload_after_update(self):
        stats = dict(STATS, syn=[])
        svc = service(stats)
        svc._stamp_fn = lambda: stats["fetched_at"]
        self.assertEqual(svc.pairs()["pairs"], [])
        stats["syn"].append([1, 2, 1000, 520])
        stats["fetched_at"] += 1
        self.assertEqual(svc.pairs()["pairs"][0]["wr"], 52)

    def test_reasons_both_directions(self):
        row = next(r for r in service().hero(1)["rows"] if r["id"] == 2)
        self.assertEqual([x["t"] for x in row["good"]], ["射手天赋无视闪避，幻影刺客的飘忽不定闪避没用"])
        self.assertEqual(row["good"][0]["q"], [["卓尔游侠", "射手天赋", "射手天赋的触发效果拥有克敌机先。"],
                                               ["幻影刺客", "飘忽不定", "提升闪避敌人攻击的技艺。"]])
        self.assertEqual(row["bad"], [])
        back = next(r for r in service().hero(2)["rows"] if r["id"] == 1)
        self.assertEqual((back["good"], [x["k"] for x in back["bad"]]), ([], ["evasion"]))

    def test_no_kb_entry_no_reasons(self):
        """知识库里没有的英雄 / 根本没有知识库：照样给统计，只是没机制理由"""
        row = next(r for r in service().hero(1)["rows"] if r["id"] == 3)
        self.assertEqual((row["good"], row["bad"]), ([], []))
        svc = service(base=None)
        self.assertIsNone(svc.index()["kb_patch"])
        self.assertTrue(all(not r["good"] and not r["bad"] for r in svc.hero(1)["rows"]))

    def test_unknown_hero(self):
        for hid in (4, 999):
            with self.assertRaises(LookupError):
                service().hero(hid)


class WhyTest(unittest.TestCase):
    """本页比选人卡片多的几组：随单位数放大 ↔ 多单位、降低治疗 ↔ 治疗、原文写明的斩杀穿保命；以及排掉的误判"""

    def why(self, a, v):
        return [(x["k"], x["t"]) for x in counters.why(a, v, counters.tags_of(a), counters.tags_of(v))]

    def test_multi_unit(self):
        es = hero(1, "撼地者", kb.Entry("回音击", "a", text="震波在敌人之间产生反射波造成伤害。"))
        pl = hero(2, "幻影长矛手", kb.Entry("灵魂之矛", "b", text="投出长矛并在目标身边产生幻象。"))
        self.assertEqual(self.why(es, pl), [("multi", "回音击的伤害随单位数放大，幻影长矛手的灵魂之矛造出的单位越多挨得越狠")])
        self.assertEqual(self.why(pl, es), [])

    def test_own_summon_explosion_not_counted(self):
        wl = hero(1, "术士", kb.Entry("混乱之祭", "a", text="召唤一个魔童，魔童死亡时会爆炸。"))
        pl = hero(2, "幻影长矛手", kb.Entry("灵魂之矛", "b", text="投出长矛并在目标身边产生幻象。"))
        self.assertEqual(self.why(wl, pl), [])

    def test_heal_cut(self):
        aa = hero(1, "远古冰魄", kb.Entry("冰晶爆轰", "a", text="受影响的敌人无法恢复生命值。"))
        dz = hero(2, "戴泽", kb.Entry("暗影波", "b", text="暗影波治疗友方单位。"))
        self.assertEqual([k for k, _ in self.why(aa, dz)], ["heal"])

    def test_execute_through_save(self):
        axe = hero(1, "斧王", kb.Entry("淘汰之刃", "a", text="斩杀生命值过低的敌人。"))
        dz = hero(2, "戴泽", kb.Entry("薄葬", "b", text="友军不会死亡。", notes=["无法阻止淘汰之刃的斩杀。"]))
        self.assertEqual(self.why(axe, dz), [("kill", "淘汰之刃的斩杀不受戴泽的薄葬保护")])
        self.assertEqual(self.why(dz, axe), [])


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mates = types.SimpleNamespace(list=lambda: [])
        svc = service(dict(STATS, syn=[[1, 3, 1000, 550]]))
        cls.srv = WebServer(types.SimpleNamespace(cfg=None), mates_service=mates, counters_service=svc).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop()

    def get(self, path):
        with urllib.request.urlopen(self.srv.url + path, timeout=5) as r:
            return json.loads(r.read())

    def test_index_and_hero(self):
        ix = self.get("/api/counters")
        self.assertTrue(ix["ok"])
        self.assertEqual(len(ix["heroes"]), 3)
        res = self.get("/api/counters/1")
        self.assertEqual((res["ok"], res["id"], len(res["rows"])), (True, 1, 2))

    def test_pairs(self):
        res = self.get("/api/counters/pairs")
        self.assertTrue(res["ok"])
        self.assertEqual([(r["a"], r["b"], r["wr"]) for r in res["pairs"]], [(1, 3, 55)])

    def test_unknown_hero_404(self):
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.get("/api/counters/999")
        self.assertEqual(cm.exception.code, 404)
        self.assertIn("999", json.loads(cm.exception.read())["message"])

    def test_no_stats_404_with_hint(self):
        """还没 update 过：回一句「先运行 update」，页面原样显示"""
        def missing():
            raise FileNotFoundError("没有数据文件 stats_r7-8_d14.json，先运行：python -m dota_assistant update")
        srv = WebServer(types.SimpleNamespace(cfg=None), mates_service=types.SimpleNamespace(list=lambda: []),
                        counters_service=counters.Service(None, db=DB, stats_fn=missing, kb_fn=lambda: None)).start()
        try:
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(srv.url + "/api/counters", timeout=5)
            self.assertEqual(cm.exception.code, 404)
            self.assertIn("update", json.loads(cm.exception.read())["message"])
        finally:
            srv.stop()

    def test_page_served(self):
        with urllib.request.urlopen(self.srv.url + "/counters.html", timeout=5) as r:
            self.assertIn("英雄克制".encode(), r.read())


if __name__ == "__main__":
    unittest.main()
