"""Offline progress and process-transport checks; no network or model calls."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import team_ab_bridge as bridge
from team_ab_worker import research_progress_message


class ResearchProgressTests(unittest.TestCase):
    def test_counter_advances_while_worker_has_no_messages(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'team_ab_worker.py').write_text(
                'import json,sys,time\njson.load(sys.stdin)\ntime.sleep(2.3)\n'+
                'print("TEAM_EVENT:"+json.dumps({"kind":"result","result":{"done":True}}),flush=True)\n',
                encoding='utf-8')
            updates = []
            with patch.object(bridge, 'ROOT', root):
                bridge.run_worker('a', {}, timeout=6, on_progress=updates.append)
        seconds = [int(item.split('本阶段累计 ')[1].split(' 秒')[0]) for item in updates]
        self.assertGreaterEqual(len(set(seconds)), 3)

    def test_blocked_console_does_not_block_heartbeat_or_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'team_ab_worker.py').write_text(
                'import json,sys,time\njson.load(sys.stdin)\n'+
                'print("collector started",flush=True)\ntime.sleep(1.3)\n'+
                'print("TEAM_EVENT:"+json.dumps({"kind":"result","result":{"done":True}}),flush=True)\n',
                encoding='utf-8')
            entered, release = threading.Event(), threading.Event()
            def blocked_print(*args, **kwargs):
                entered.set()
                release.wait(8)
            updates = []
            try:
                with patch.object(bridge, 'ROOT', root), patch.object(bridge, 'print', blocked_print, create=True):
                    started = time.monotonic()
                    result = bridge.run_worker('a', {}, timeout=5, on_progress=updates.append)
                    self.assertTrue(entered.is_set())
                    self.assertFalse(release.is_set())
                    self.assertEqual(result, {'done': True})
                    self.assertGreaterEqual(len(updates), 2)
                    self.assertLess(time.monotonic()-started, 4)
            finally:
                release.set()

    def test_console_failure_never_changes_worker_result(self):
        with patch.object(bridge, 'print', side_effect=OSError('offline log sink'), create=True):
            relay = bridge.WorkerLogRelay('a')
            relay.write('ordinary diagnostic')
            relay.close()
        self.assertFalse(relay.thread.is_alive())

    def test_blocked_console_cannot_disable_worker_timeout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root/'team_ab_worker.py').write_text(
                'import json,sys,time\njson.load(sys.stdin)\n'+
                'print("collector started",flush=True)\ntime.sleep(20)\n', encoding='utf-8')
            entered, release = threading.Event(), threading.Event()
            def blocked_print(*args, **kwargs):
                entered.set()
                release.wait(8)
            try:
                with patch.object(bridge, 'ROOT', root), patch.object(bridge, 'print', blocked_print, create=True):
                    started = time.monotonic()
                    with self.assertRaisesRegex(TimeoutError, 'A采集等待超时'):
                        bridge.run_worker('a', {}, timeout=0.6)
                    self.assertTrue(entered.is_set())
                    self.assertFalse(release.is_set())
                    self.assertLess(time.monotonic()-started, 3)
            finally:
                release.set()

    def test_log_backlog_is_bounded_and_close_does_not_wait_for_sink(self):
        entered, release = threading.Event(), threading.Event()
        def blocked_print(*args, **kwargs):
            entered.set()
            release.wait(8)
        relay = None
        try:
            with patch.object(bridge, 'print', blocked_print, create=True):
                relay = bridge.WorkerLogRelay('a')
                relay.write('first message')
                self.assertTrue(entered.wait(2))
                for index in range(300):
                    relay.write(f'line {index}')
                self.assertLessEqual(relay.pending.qsize(), 128)
                self.assertGreater(relay.dropped, 0)
                relay.close()
                self.assertTrue(relay.thread.is_alive())
                release.set()
                relay.thread.join(timeout=2)
        finally:
            release.set()
            if relay is not None:
                relay.thread.join(timeout=2)
        self.assertFalse(relay.thread.is_alive())

    def test_current_page_and_download_survive_unchanged_approved_count(self):
        count, summary = research_progress_message('通过 1 份（图片 0，视频 1）', 0)
        self.assertEqual(count, 1)
        for activity in ('[浏览 48/280] 青岛新闻网：崂山文章',
                         '[素材下载] 正在下载视频；单份下载时限 120 秒',
                         '[文件校验] 视频已下载，正在进行基础文件检查',
                         '[素材筛选] video asset_1；正在等待模型审核'):
            count, detail = research_progress_message(activity, count)
            self.assertEqual(count, 1)
            self.assertIn(activity, detail)
            self.assertIn('当前通过 1 份', detail)

    def test_elapsed_phase_and_actual_silence_are_distinct(self):
        message = bridge.worker_progress_status('正在下载视频', 100, 410, 417)
        self.assertIn('本阶段累计 317 秒', message)
        self.assertNotIn('距后台上次消息', message)
        message = bridge.worker_progress_status('正在下载视频', 100, 350, 417)
        self.assertIn('距后台上次消息 67 秒', message)

    def test_progress_never_exposes_environment_secret(self):
        secret = 'offline-private-key-abcdef'
        with patch.dict('os.environ', {'DATA_OPENAI_API_KEY': secret}):
            _, detail = research_progress_message('[访问诊断] '+secret, 0)
        self.assertNotIn(secret, detail)
        self.assertIn('[REDACTED]', detail)

    def test_real_child_process_forwards_latest_operation_and_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            script = ('import json,sys,time\njson.load(sys.stdin)\n'+
                'print("TEAM_EVENT:"+json.dumps({"kind":"progress","message":"opening page 48/280"}),flush=True)\n'+
                'time.sleep(1.1)\n'+
                'print("TEAM_EVENT:"+json.dumps({"kind":"progress","message":"downloading video"}),flush=True)\n'+
                'time.sleep(1.1)\n'+
                'print("TEAM_EVENT:"+json.dumps({"kind":"result","result":{"done":True}}),flush=True)\n')
            (root/'team_ab_worker.py').write_text(script, encoding='utf-8')
            updates = []
            with patch.object(bridge, 'ROOT', root):
                result = bridge.run_worker('a', {'prompt':'offline'}, timeout=10, on_progress=updates.append)
        self.assertEqual(result, {'done':True})
        self.assertTrue(any('opening page 48/280' in item for item in updates))
        self.assertTrue(any('downloading video' in item for item in updates))


if __name__ == '__main__':
    unittest.main()
