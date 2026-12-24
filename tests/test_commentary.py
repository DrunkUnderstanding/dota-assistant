"""录像解说只用本地对线和死亡记录中的必要字段。"""
import json
import tempfile
import unittest
from pathlib import Path

from dota_assistant.app import commentary


class CommentaryTest(unittest.TestCase):
    def test_match_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lanes = root / "lane_log.jsonl"
            self.assertEqual(commentary.matches(lanes, root), [])
            row = {"match": "71", "at": "2026-12-10T17:15:10", "clock": 183, "hero_name": "主宰",
                   "player": {"last_hits": 20, "steamid": "private"}}
            rows = [row, row, dict(row, match="本地1"), dict(row, match=0), dict(row, match="72", clock=0)]
            lanes.write_text("broken\n" + "\n".join(map(json.dumps, rows)), encoding="utf-8")
            pushes = [{"map": {"matchid": 71, "clock_time": clock}, "player": {"deaths": count}}
                      for clock, count in [(56, 0), (57, 1), (58, 1)]]
            for i in range(2):
                (root / f"20261210-17000{i}.json").write_text(json.dumps({"pushes": pushes}), encoding="utf-8")
            (root / "bad.json").write_text("{", encoding="utf-8")
            result = commentary.matches(lanes, root)
            self.assertEqual([g["id"] for g in result], ["72", "71"])
            self.assertEqual(result[1], {"id": "71", "date": "2026-12-10", "hero": "主宰",
                                        "events": [{"clock": 57, "title": "第 1 次死亡"},
                                                   {"clock": 183, "title": "对线 · 20 正补"}]})
