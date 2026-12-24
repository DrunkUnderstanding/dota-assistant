"""实时选人操作完成时，网页能读到相应的快照。"""
import json
import unittest
from concurrent.futures import Future
from unittest import mock

from tests.test_engine import AXE
from tests.test_webui import make_live


class LiveSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.live = make_live()
        self.addCleanup(self.live.close)
        self.live.refresh()
        self.live.publish()

    def test_slot_edit_published_before_completion(self):
        live = self.live
        events = live.subscribe()
        self.addCleanup(live.unsubscribe, events)
        events.get_nowait()  # 订阅时送来的初始快照
        seen = []
        fut = Future()
        # 完成回调同步执行，能稳定模拟网页在操作返回后立即读取状态，无需靠线程调度碰运气。
        fut.add_done_callback(lambda _: seen.append((live.current_snapshot, events.qsize())))
        edit = {"type": "set_slot", "side": "dire", "index": 0, "text": AXE.name_cn}
        live._run(live.action, (edit,), fut)

        self.assertEqual(fut.result(timeout=0), live.message)
        snap, queued = seen[0]
        self.assertEqual(json.loads(snap)["slots"]["dire"][0]["hero_id"], AXE.id)
        self.assertEqual(queued, 1)
        self.assertEqual(events.get_nowait(), snap)

    def test_action_error_published_before_completion(self):
        live = self.live
        seen = []
        fut = Future()
        fut.add_done_callback(lambda _: seen.append(json.loads(live.current_snapshot)["status"]["message"]))
        with self.assertLogs("dota_assistant.app.live.core", level="ERROR"):
            live._run(live.action, ({"type": "set_slot", "side": "dire", "index": 5},), fut)
        with self.assertRaisesRegex(ValueError, "格子不存在"):
            fut.result(timeout=0)
        self.assertIn("格子不存在", seen[0])

    def test_snapshot_failure_keeps_last_good_state_and_allows_recovery(self):
        live = self.live
        before = live.current_snapshot
        fut = Future()
        with self.assertLogs("dota_assistant.app.live.core", level="ERROR"), \
                mock.patch.object(live, "snapshot", return_value={"bad": object()}):
            live._run(live.action, ({"type": "set_bans", "text": AXE.name_cn},), fut)
        self.assertEqual(live.current_snapshot, before)
        with self.assertRaisesRegex(RuntimeError, "快照"):
            fut.result(timeout=0)
        live._run(live.refresh, (), None)  # 下一次定时任务仍能推送
        self.assertEqual(json.loads(live.current_snapshot)["bans_text"], AXE.name_cn)

    def test_cancelled_edit_does_not_run(self):
        fut = Future()
        fut.cancel()
        self.live._run(self.live.action, ({"type": "set_bans", "text": AXE.name_cn},), fut)
        self.assertEqual(self.live.bans_text, "")
