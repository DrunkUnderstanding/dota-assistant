"""一键启动不等 OpenDota，补丁切换和更新结果只在 Live 队列里生效。"""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import requests

from dota_assistant import kb
from dota_assistant.app import start, update
from dota_assistant.app.live import Live
from dota_assistant.core import cache
from dota_assistant.core.config import Config
from dota_assistant.core.heroes import HeroDB
from dota_assistant.sources import assets, http, stats
from dota_assistant.vision.recognize import Calibration, TemplateBank
from tests.test_engine import HEROES, PL, make_stats


class BackgroundUpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = Config(stratz_token="test", ai_plan=False)
        self.enterContext(mock.patch.object(stats, "DATA_DIR", self.root))
        self.enterContext(mock.patch.object(assets, "load_heroes", side_effect=lambda: HeroDB(HEROES)))
        self.enterContext(mock.patch.object(assets, "ICONS_DONE", self.root))
        self.enterContext(mock.patch.object(assets, "ITEM_ICON_DIR", self.root))
        self.enterContext(mock.patch.object(kb.KnowledgeBase, "load", return_value=None))
        self.enterContext(mock.patch.object(stats, "load_positions", return_value=None))
        self.enterContext(mock.patch("builtins.print"))
        self.patch = self.enterContext(mock.patch.object(stats, "patch_start", return_value=("7.42a", 100)))
        self.download = self.enterContext(mock.patch.object(update, "update"))
        stats.require_patch()
        (self.root / "heroes.json").touch()
        self.path = stats.stats_path(self.cfg)
        self.save(("7.42a", 100), 10)
        os.utime(self.path, (1, 1))

    def save(self, patch, matches):
        cache.write_json(self.path, dict(make_stats({}), patch=patch[0], sample_start=patch[1], matches=matches))

    def launch(self):
        bank = TemplateBank(self.root, self.root, allow_empty=True)
        self.live = Live(self.cfg, use_hotkeys=False, use_gsi=False, bank=bank, calibration=Calibration(),
                         overlay_file=self.root / "overlay.json", allow_pending=True)
        self.live.mode = "manual"
        self.live.start()
        self.addCleanup(self.live._thread.join, 2)
        self.addCleanup(self.live.close)
        return self.live

    def sync(self):
        return self.live.submit(self.live.overlay_view).result(timeout=2)

    def test_slow_refresh_keeps_draft_usable_and_reloads(self):
        live = self.launch()
        blocked, release = threading.Event(), threading.Event()

        def download(cfg, *, patch, on_heroes):
            blocked.set()
            if release.wait(5):
                self.save(patch, 20)

        self.download.side_effect = download
        worker = threading.Thread(target=start.refresh_data, args=(live,), daemon=True)
        worker.start()
        try:
            self.assertTrue(blocked.wait(2))
            self.assertEqual(self.sync()["kind"], "draft")
            self.assertEqual(live.advisor.engine.matches, 10)
            live.submit(live.action, {"type": "set_bans", "text": PL.name_cn}).result(timeout=2)
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self.sync()["kind"], "draft")
        self.assertEqual(live.advisor.engine.matches, 20)
        self.assertEqual(live.prev_draft.bans, [PL])

    def test_failed_refresh_keeps_only_same_patch(self):
        live = self.launch()
        cached = live.advisor
        self.download.side_effect = http.APIError("429")
        start.refresh_data(live)
        self.assertEqual(self.sync()["kind"], "draft")
        self.assertIs(live.advisor, cached)
        self.patch.return_value = ("7.42b", 200)
        with self.assertLogs(start.log, "ERROR"):
            start.refresh_data(live)
        self.assertEqual(self.sync()["kind"], "notice")
        self.assertIsNone(live.advisor)
        self.assertIn("失败", live.data_pending)
        with self.assertRaises(FileNotFoundError):
            stats.load_stats(self.cfg)

    def test_revised_cutoff_pauses_before_downloading(self):
        live = self.launch()
        self.patch.return_value = ("7.42a", 101)
        during = []

        def download(cfg, *, patch, on_heroes):
            during.append(self.sync()["kind"])
            self.save(patch, 30)

        self.download.side_effect = download
        start.refresh_data(live)
        self.assertEqual(during, ["notice"])
        self.assertEqual(self.sync()["kind"], "draft")
        self.assertEqual(live.advisor.engine.matches, 30)

    def test_first_run_no_stats_or_templates(self):
        self.path.unlink()
        live = self.launch()
        self.assertEqual(self.sync()["kind"], "notice")
        self.download.side_effect = lambda cfg, **kw: self.save(kw["patch"], 40)
        start.refresh_data(live)
        self.assertEqual(self.sync()["kind"], "draft")
        self.assertEqual(live.advisor.engine.matches, 40)

    def test_failed_replace_preserves_cache(self):
        before = self.path.read_bytes()
        with mock.patch.object(Path, "replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.save(("7.42b", 200), 50)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(list(self.root.glob("*.tmp")))


class ExplorerRetryTest(unittest.TestCase):
    def test_waits_for_server_then_paces_only_explorer(self):
        limited = mock.Mock(status_code=429, text="minute rate limit exceeded", headers={"Retry-After": "75"})
        busy = mock.Mock(status_code=503, headers={})
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"rows": []}
        with mock.patch.object(http, "_explorer", threading.local()), \
                mock.patch.object(http._session, "get", side_effect=[busy, limited, ok, ok, ok]), \
                mock.patch.object(http.time, "monotonic", return_value=123), \
                mock.patch.object(http.time, "sleep") as sleep, self.assertLogs(http.logger, "WARNING"):
            http._sql("SELECT 1")
            http._get(f"{http.OPENDOTA}/heroStats")
            self.assertEqual(sleep.call_args_list, [mock.call(5), mock.call(75)])
            http._sql("SELECT 2")
            sleep.assert_called_with(http.EXPLORER_INTERVAL)

    def test_retry_budget(self):
        r = requests.Response()
        r.status_code, r._content = 429, b"minute rate limit exceeded"
        with mock.patch.object(http, "_explorer", threading.local()), \
                mock.patch.object(http._session, "get", return_value=r) as get, \
                mock.patch.object(http.time, "sleep"), self.assertLogs(http.logger, "WARNING"):
            with self.assertRaises(requests.HTTPError):
                http._sql("SELECT 1")
        self.assertEqual(get.call_count, 4)
