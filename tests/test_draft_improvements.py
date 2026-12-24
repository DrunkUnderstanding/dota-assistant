"""选人反制提示：同一份统计反复切换阵容，排序和风险扣分都要跟着更新。"""
import unittest
from unittest.mock import patch

from dota_assistant.core.heroes import HeroDB
from dota_assistant.domain import engine
from tests.test_engine import AXE, CM, HEROES, PL, TIDE, WK, make_stats


class CounterRiskTest(unittest.TestCase):
    def test_reuse_order_across_drafts(self):
        eng = engine.Engine(HeroDB(HEROES), make_stats({}))
        # 对位全是五五开，同分时仍按英雄 id 从大到小。第一次禁掉的英雄随后可以恢复。
        def ids(taken):
            return [e for e, _ in eng.counter_risk(AXE.id, taken, 3)[1]]

        self.assertEqual(ids({WK.id}), [TIDE.id, PL.id, CM.id])
        with patch.object(eng, "advantage", wraps=eng.advantage) as lookup:
            self.assertEqual(ids(set()), [WK.id, TIDE.id, PL.id])
            self.assertLessEqual(lookup.call_count, engine.RISK_TOP)
        self.assertEqual(ids({WK.id, TIDE.id, PL.id}), [CM.id])
        self.assertEqual(ids({WK.id, TIDE.id, PL.id, CM.id}), [])

    def test_sample_floor_and_remaining_picks(self):
        # 高胜率但总局数不够的英雄不能进克星榜。暂时打开风险权重，验证只平均还能选的英雄。
        over = {(WK.id, h.id): (100, 0.9) for h in HEROES if h != WK}
        over[CM.id, AXE.id] = (10000, 0.6)
        stats = make_stats(over)
        eng = engine.Engine(HeroDB(HEROES), stats)
        taken = {TIDE.id, PL.id}
        advantage = eng.advantage(CM.id, AXE.id)
        self.assertNotEqual(advantage, 0)
        with patch.object(engine, "W_RISK", 0.5):
            self.assertEqual(eng.counter_risk(AXE.id, taken, 2), (advantage, [(CM.id, advantage)]))
            self.assertEqual(eng.counter_risk(AXE.id, taken, 0), (0.0, [(CM.id, advantage)]))
