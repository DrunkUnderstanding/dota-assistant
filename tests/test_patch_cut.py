"""版本更新以后的胜率只用更新以后的数据（玩家 2026-11-19 定）：上线时间怎么取、克制 / 配合按 start_time 切、
STRATZ 分位置 / 对线挑哪一周、版本是这周中间上的时候怎么办。全部假接口，不联网。"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dota_assistant.core.config import Config
from dota_assistant.sources import http, player, stats

W = stats.WEEK
CUR = 2968 * W                    # 2026-11-19 00:00 UTC（星期四），STRATZ 的一周从这开始
P742 = ("7.42", CUR - 9513)       # 7.42 真上线：11-18 21:28 UTC
CFG = Config(rank_min=7, rank_max=8, days=14, stratz_token="x")


class PatchStartTest(unittest.TestCase):
    def fake_get(self, od, valve, news=()):
        def get(url, **params):
            if url == stats.STEAM_NEWS:
                return {"appnews": {"newsitems": news}}
            if "constants/patch" in url:
                if isinstance(od, Exception):
                    raise od
                return od
            if isinstance(valve, Exception):
                raise valve
            return {"patches": valve}
        return get

    OD = [{"name": "7.41", "date": "2026-03-24T00:50:59.580Z"}, {"name": "7.42", "date": "2026-11-18T21:28:07.019Z"}]

    def test_take_later_of_two_sources(self):
        valve = [{"patch_number": "7.41f", "patch_timestamp": 1789455600},
                 {"patch_number": "7.42", "patch_timestamp": 1794988800}]   # 当天 08:00，比真上线早
        with mock.patch.object(http, "_get", self.fake_get(self.OD, valve)):
            self.assertEqual(stats.patch_start(log=lambda m: None), ("7.42", 1795037287))

    def test_letter_patch_uses_its_own_announcement(self):
        valve = [{"patch_number": "7.41f", "patch_timestamp": 1789455600},
                 {"patch_number": "7.42", "patch_timestamp": 1794988800},
                 {"patch_number": "7.42a", "patch_timestamp": 1795507200}]
        news = [{"title": "7.42 Gameplay Update", "date": 1795032046},
                {"title": "7.42a Gameplay Patch", "date": 1795563544}]
        for od in (self.OD, http.APIError("x")):
            with mock.patch.object(http, "_get", self.fake_get(od, valve, news)):
                self.assertEqual(stats.patch_start(log=lambda m: None), ("7.42a", 1795563544))
        valve.append({"patch_number": "7.42b", "patch_timestamp": 1796000000})
        with mock.patch.object(http, "_get", self.fake_get(self.OD, valve, news)):
            self.assertEqual(stats.patch_start(log=lambda m: None), ("7.42b", 1796000000 + 86400))

    def test_new_major_before_opendota(self):
        valve = [{"patch_number": "7.42b", "patch_timestamp": 1796000000},
                 {"patch_number": "7.43", "patch_timestamp": 1797000000}]   # OpenDota 还没收录 7.43
        with mock.patch.object(http, "_get", self.fake_get(self.OD, valve)):
            self.assertEqual(stats.patch_start(log=lambda m: None), ("7.43", 1797000000 + 86400))

    def test_one_source_down(self):
        down = http.APIError("x")
        for od in (self.OD, down):
            with mock.patch.object(http, "_get", self.fake_get(od, down)):
                with self.assertRaises(http.APIError):
                    stats.require_patch(log=lambda m: None)


class StratzWeekTest(unittest.TestCase):
    def test_old_patch_explicit_week(self):
        self.assertEqual(stats.stratz_week(("7.41f", CUR - 3 * W), now=CUR + 100), CUR)

    def test_patch_before_this_week(self):
        self.assertEqual(stats.stratz_week(P742, now=CUR + 3600), CUR)          # 7.42：当周是上线以后才开始的
        self.assertEqual(stats.stratz_week(P742, now=CUR + W - 1), CUR)

    def test_patch_mid_week(self):
        self.assertIs(stats.stratz_week(("x", CUR + 86400), now=CUR + 2 * 86400), False)
        self.assertEqual(stats.stratz_week(("x", CUR + 86400), now=CUR + 2 * W + 1), CUR + 2 * W)


class FetchStatsTest(unittest.TestCase):
    def test_explorer_minute_limit_recovers(self):
        import threading
        limited = mock.Mock(status_code=429, text='{"error":"minute rate limit exceeded"}')
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"rows": [{"a": 150, "b": 1}]}
        with mock.patch.object(http, "_explorer", threading.local()), \
                mock.patch.object(http._session, "get", side_effect=[limited, ok]), \
                mock.patch.object(http.time, "sleep") as sleep, self.assertLogs(http.logger, level="WARNING"):
            self.assertEqual(http._sql("SELECT 150 a, 1 b"), [{"a": 150, "b": 1}])
        self.assertGreaterEqual(sleep.call_args.args[0], 60)

    def run_fetch(self, patch, now, probes=()):
        sqls = []
        times = iter(probes)

        def sql(q):
            sqls.append(q)
            if q.startswith("SELECT start_time"):
                return [{"start_time": next(times, 1)}]
            return [{"m": 9_095_964_277}] if "min(match_id)" in q else []
        with mock.patch.object(http, "_get", return_value=[{"match_id": 9_097_453_426}]), \
                mock.patch.object(http, "_sql", sql), mock.patch.object(stats.time, "time", return_value=now):
            out = stats.fetch_stats(CFG, log=lambda m: None, patch=patch)
        return out, sqls

    def test_new_patch_cuts_by_start_time(self):
        out, sqls = self.run_fetch(P742, now=CUR + 26 * 3600)
        self.assertEqual(out["since"], P742[1])
        self.assertEqual(out["patch"], "7.42")
        self.assertEqual(out["lo_id"], 9_095_964_276)                  # 从上线后第一局开始，不是往前 14 天
        chunks = [q for q in sqls if q.startswith("WITH m")]
        self.assertTrue(chunks)
        self.assertTrue(all(f"start_time >= {P742[1]}" in q for q in chunks))

    def test_min_query_timeout_falls_back_to_estimate(self):
        """explorer 查上线后第一局超时（2026-11-20 实测）：不让整次更新失败，按上线时长估算起点，分块照样按 start_time 切"""
        sqls = []

        def sql(q):
            sqls.append(q)
            if "min(match_id)" in q:
                raise http.APIError("OpenDota explorer 出错：Error: Query read timeout")
            return []
        now = CUR + 26 * 3600
        with mock.patch.object(http, "_get", return_value=[{"match_id": 9_097_453_426}]), \
                mock.patch.object(http, "_sql", sql), mock.patch.object(stats.time, "time", return_value=now):
            out = stats.fetch_stats(CFG, log=lambda m: None, patch=P742)
        ago = (now - P742[1]) / 86400
        self.assertEqual(out["since"], P742[1])
        self.assertEqual(out["lo_id"], 9_097_453_426 - int((ago + 1) * stats.IDS_PER_DAY) - 1)
        chunks = [q for q in sqls if q.startswith("WITH m")]
        self.assertTrue(chunks and all(f"start_time >= {P742[1]}" in q for q in chunks))

    def test_old_patch_still_filters_and_extends_short_id_estimate(self):
        out, sqls = self.run_fetch(("7.41f", 1789455600), now=CUR, probes=[CUR - W])
        self.assertIsNone(out["since"])
        self.assertEqual(out["sample_start"], CUR - 2 * W)
        self.assertLess(out["lo_id"], 9_097_453_426 - 14 * stats.IDS_PER_DAY)
        chunks = [q for q in sqls if q.startswith("WITH m")]
        self.assertTrue(chunks and all(f"start_time >= {CUR - 2 * W}" in q for q in chunks))


class PatchCacheTest(unittest.TestCase):
    def test_patch_change_rejects_previous_files_even_if_refresh_fails(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(stats, "DATA_DIR", Path(d)), \
                mock.patch.object(stats, "OPENDOTA_POSITIONS", Path(d) / "od.json"), \
                mock.patch.object(player, "PLAYER_FILE", Path(d) / "player.json"), \
                mock.patch.object(stats, "patch_start", side_effect=[P742, ("7.42a", CUR + 100)]):
            stats.require_patch()
            data = {"patch": "7.42", "since": P742[1], "heroes": {"1": {"1": [10, 5]}},
                    "positions": {"1": {"1": {"2": [3, 1]}}}, "account_id": 1, "matches": 10}
            for p in (stats.stats_path(CFG), stats.positions_path(CFG), stats.lanes_path(CFG), player.PLAYER_FILE):
                p.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(stats.load_stats(CFG)["matches"], 10)
            self.assertTrue(stats.load_lanes(CFG))
            stats.require_patch()
            with self.assertRaises(FileNotFoundError):
                stats.load_stats(CFG)
            self.assertIsNone(stats.load_positions(CFG))
            self.assertIsNone(stats.load_lanes(CFG))
            self.assertEqual(player.load_player(Config(account_id=1))["heroes"], {})

    def test_midweek_patch_hides_old_brief_data(self):
        from dota_assistant.domain import brief
        with mock.patch.object(stats, "known_patch", return_value=("7.42a", CUR + 1)), \
                mock.patch.object(stats.time, "time", return_value=CUR + 86400), \
                mock.patch.object(brief, "_cached", side_effect=AssertionError("不能读取旧周")):
            self.assertFalse(brief.fetch_curves(CFG))
            self.assertFalse(brief.fetch_hero(CFG, 1, 1))

    def test_player_both_sources_filter_start_and_skip_missing_time(self):
        cfg = Config(account_id=1, stratz_token="x")
        times = (CUR, CUR - 1, None)
        page = [{"startDateTime": t, "players": [{"heroId": 1, "position": "POSITION_1", "isVictory": True}]}
                for t in times]
        od = [{"start_time": t, "hero_id": 1, "player_slot": 0, "radiant_win": True} for t in times]
        for result, pos in (({"player": {"matches": page}}, "1"), (http.APIError("超时"), "0")):
            with mock.patch.object(http, "_stratz", side_effect=[result]), \
                    mock.patch.object(http, "_get", side_effect=lambda url, **kw: od if url.endswith("/matches") else {}):
                me = player.fetch_player(cfg, ("7.42a", CUR), log=lambda m: None)
            self.assertEqual(me["heroes"], {"1": {pos: [1, 1]}})


class StratzPositionsTest(unittest.TestCase):
    def test_week_passed(self):
        seen = {}

        def fake(cfg, q, **kw):
            seen.update(kw)
            return {"heroStats": {"stats": [{"heroId": 1, "position": "POSITION_1", "matchCount": 10, "winCount": 6}]}}
        with mock.patch.object(http, "_stratz", fake), mock.patch.object(stats.time, "time", return_value=CUR + 3600):
            out = stats.fetch_positions(CFG, P742, log=lambda m: None)
        self.assertEqual(seen["w"], CUR)
        self.assertEqual(out["heroes"]["1"]["1"], [10, 6])
        self.assertEqual(out["patch"], "7.42")

    def test_mid_week_sums_days_and_hours_after_patch(self):
        patch = ("7.42a", CUR + 86400 + 10 * 3600)        # 星期五 10:00 上的
        d1, d2 = CUR + 86400, CUR + 2 * 86400              # 上线那天（有一半旧版本，不要）、第二天
        h = d2 + 86400                                     # 第三天：按天的还没出，用按小时的

        def fake(cfg, q, b, p):
            self.assertEqual(b, ["DIVINE", "IMMORTAL"])
            if p != ["POSITION_2"]:
                return {"heroStats": {"d": [], "h": []}}
            return {"heroStats": {
                "d": [{"day": d1, "heroId": 5, "matchCount": 100, "winCount": 40},
                      {"day": d2, "heroId": 5, "matchCount": 50, "winCount": 30}],
                "h": [{"hour": patch[1] - 3600, "heroId": 5, "matchCount": 9, "winCount": 9},     # 上线前一小时：不要
                      {"hour": patch[1], "heroId": 5, "matchCount": 4, "winCount": 2},           # 上线那天按小时补
                      {"hour": d2 + 3600, "heroId": 5, "matchCount": 7, "winCount": 7},          # 第二天按天已经有了：不重复算
                      {"hour": h, "heroId": 5, "matchCount": 3, "winCount": 1}]}}
        with mock.patch.object(http, "_stratz", fake), mock.patch.object(stats.time, "time", return_value=h + 7200):
            out = stats.fetch_positions(CFG, patch, log=lambda m: None)
        self.assertEqual(out["heroes"]["5"], {"2": [50 + 4 + 3, 30 + 2 + 1]})
        self.assertEqual(out["min_minutes"], 0)

    def test_lanes_mid_week_none(self):
        with mock.patch.object(http, "_stratz", side_effect=AssertionError("不该调")), \
                mock.patch.object(stats.time, "time", return_value=CUR + 2 * 86400):
            self.assertIsNone(stats.fetch_lanes(CFG, [1], log=lambda m: None, patch=("x", CUR + 86400)))


class StartupUpdateTest(unittest.TestCase):
    """启动时要不要全量更新：克制数据是新版本上线前拉的马上更新，上线头几天一天一更"""

    def setUp(self):
        import os
        import time
        from dota_assistant.app import start
        self.start, self.json, self.os, self.time = start, json, os, time
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        p = mock.patch.object(stats, "DATA_DIR", d)
        p.start()
        self.addCleanup(p.stop)
        (d / "heroes.json").write_text("[]", encoding="utf-8")
        self.path = stats.stats_path(CFG)

    def write(self, age_hours, **extra):
        now = self.time.time()
        self.path.write_text(self.json.dumps({"fetched_at": int(now - age_hours * 3600), **extra}), encoding="utf-8")
        self.os.utime(self.path, (now - age_hours * 3600,) * 2)
        return now

    def reason(self, patch):
        return self.start.full_update_reason(CFG, patch_start=lambda log: patch)

    def test_missing(self):
        self.assertIn("第一次", self.reason(None))

    def test_fresh_same_patch(self):
        now = self.write(5, patch="7.42", sample_start=int(self.time.time()) - 86400)
        self.assertIsNone(self.reason(("7.42", int(now - 10 * 86400))))
        self.assertIn("7.42a 上线了", self.reason(("7.42a", int(now - 2 * 86400))))

    def test_new_patch_after_fetch(self):
        now = self.write(5)
        self.assertIn("7.43 上线了", self.reason(("7.43", int(now - 3600))))

    def test_recent_fetch_without_patch_cut_is_not_evidence(self):
        now = self.write(1, patch="7.42a", since=None)
        self.assertIn("7.42a", self.reason(("7.42a", int(now - 20 * 86400))))

    def test_failed_refresh_only_falls_back_within_patch(self):
        from dota_assistant.app import update
        self.write(1, patch="7.42a", since=CUR)
        with mock.patch.object(stats, "patch_start", side_effect=[("7.42a", CUR), None, ("7.42b", CUR + 1)]), \
                mock.patch.object(update, "update", side_effect=http.APIError("超时")), \
                mock.patch("builtins.print"):
            stats.require_patch()
            self.start.ensure_data(CFG)  # 暂时断网，上次确认的仍是 7.42a
            with self.assertRaisesRegex(RuntimeError, "没有可用的当前版本胜率"):
                self.start.ensure_data(CFG)  # 已确认 7.42b，不能回退到 7.42a

    def test_early_patch_daily(self):
        since = int(self.time.time()) - 2 * 86400
        self.write(25, patch="7.42", since=since)
        self.assertIn("一天一更", self.reason(("7.42", since)))
        self.write(5, patch="7.42", since=since)
        self.assertIsNone(self.reason(("7.42", since)))

    def test_offline_keeps_data(self):
        self.write(5)
        self.assertIsNone(self.reason(None))

    def test_three_days(self):
        self.write(73)
        self.assertIn("3 天", self.reason(None))


class EnsureKbTest(unittest.TestCase):
    """知识库也跟到字母小版本：每次启动问一下 Valve 当前版本"""

    def run_ensure(self, local, current):
        from dota_assistant import kb
        from dota_assistant.app import start, update
        from dota_assistant.core.heroes import Hero, HeroDB
        calls = []
        heroes = HeroDB([Hero(1, "antimage", "敌法师", "Anti-Mage", (), "agi")])
        with mock.patch.object(kb, "local_status", return_value=(local, {1})), \
                mock.patch.object(kb, "update", lambda ids, log=None, force=False: calls.append(("kb", ids, force))), \
                mock.patch.object(update, "fetch_icons", lambda log=None: calls.append(("icons",))), \
                mock.patch("dota_assistant.sources.assets.load_heroes", return_value=heroes), \
                mock.patch("builtins.print"):
            changed = start.ensure_kb(current_patch=lambda: current)
        return changed, calls

    def test_same_patch_no_fetch(self):
        self.assertEqual(self.run_ensure("7.42a", "7.42a"), (False, []))

    def test_letter_patch_refetches(self):
        changed, calls = self.run_ensure("7.42", "7.42a")
        self.assertTrue(changed)
        self.assertEqual(calls, [("kb", [1], True), ("icons",)])

    def test_no_local_kb(self):
        self.assertTrue(self.run_ensure(None, "7.42a")[0])


class NewHeroTest(unittest.TestCase):
    def test_check_by_id_and_use_full_english_name(self):
        from dota_assistant.app import start
        from dota_assistant.core.heroes import Hero, HeroDB
        from dota_assistant.sources import assets
        old = HeroDB([Hero(155, "largo", "朗戈", "Largo", (), "str")])
        od = [{"id": 150, "name": "npc_dota_hero_bex", "localized_name": "Bex",
               "roles": ["Support"], "primary_attr": "int", "img": "/heroes/bex.png"}]
        valve = {"id": 150, "name_loc": "贝格至友", "name_english_loc": "Bex & Bogg"}
        with mock.patch.object(assets, "load_heroes", return_value=old), \
                mock.patch.object(http, "_get", side_effect=[od, http.APIError("断网"),
                                  {"result": {"data": {"heroes": [valve]}}}, od]):
            self.assertIn("Bex", start.new_hero_reason())
            self.assertIsNone(start.new_hero_reason())
            h = assets.fetch_heroes()[0]
        self.assertEqual((h["name_cn"], h["name_en"], h["key"]), ("贝格至友", "Bex & Bogg", "bex"))

    def test_same_patch_repairs_only_missing_hero_and_retries_on_failure(self):
        import json
        import tempfile
        from pathlib import Path
        from dota_assistant import kb
        from dota_assistant.app import start, update
        from dota_assistant.core.heroes import Hero, HeroDB
        from dota_assistant.sources import assets
        heroes = HeroDB([Hero(155, "largo", "朗戈", "Largo", (), "str"),
                         Hero(150, "bex", "贝格至友", "Bex & Bogg", (), "int")])
        self.assertEqual(heroes.find("小贝").id, 150)
        old = {"patch": "7.42a", "heroes": [{"id": 155}], "items": [{"id": 1}]}
        hero = {"id": 150, "abilities": [{"name": "bex_cosmic_horrors"}]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(kb, "KB_DIR", Path(d)), \
                mock.patch.object(assets, "load_heroes", return_value=heroes), \
                mock.patch.object(kb, "current_patch", return_value="7.42a"), \
                mock.patch.object(kb, "_update_cd_ops"), mock.patch.object(update, "fetch_icons") as icons, \
                mock.patch.object(kb, "_get", side_effect=[{"result": {"data": {"heroes": []}}},
                                  {"result": {"data": {"heroes": [hero]}}}]) as get:
            path = Path(d) / "kb.json"
            path.write_text(json.dumps(old), encoding="utf-8")
            with self.assertRaises(ValueError):
                start.ensure_kb()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), old)
            self.assertTrue(start.ensure_kb())
            self.assertFalse(start.ensure_kb())
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["heroes"], old["heroes"] + [hero])
            self.assertEqual(saved["items"], old["items"])
            self.assertEqual(get.call_args_list, [mock.call(f"{kb.FEED}/herodata?language=schinese&hero_id=150")] * 2)
            icons.assert_called_once()


if __name__ == "__main__":
    unittest.main()
