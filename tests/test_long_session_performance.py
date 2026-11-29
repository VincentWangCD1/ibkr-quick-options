"""Long-session display and journal regressions. No broker connections."""
from collections import deque
from datetime import datetime, timedelta
import json
from pathlib import Path
import queue
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

from app import App
from tests.test_app_state import controller, Variable, Widget
from usage_logs import BEIJING, ReportStore, record


class JournalRefreshTests(unittest.TestCase):
    def test_warm_reports_only_decode_new_rows_including_backdated_peer_write(self):
        stamp = datetime(2026, 11, 25, 12, tzinfo=BEIJING)
        with tempfile.TemporaryDirectory() as folder:
            store, peer = ReportStore(folder), ReportStore(folder)
            try:
                for i in range(100):
                    store.add(record("diagnostic", f"old {i}", timestamp=stamp))
                store.refresh(generated=stamp)
                late = record("request_dispatched", timestamp=stamp-timedelta(hours=1), action="buy")
                peer.add(late)
                peer.commit()
                with patch("usage_logs.json.loads", wraps=json.loads) as decode:
                    store.refresh(generated=stamp)
                    self.assertEqual(decode.call_count, 2)  # One new record in each period.
                    store.refresh(generated=stamp)
                    self.assertEqual(decode.call_count, 2)
                daily = next(Path(folder, "daily").rglob("*.jsonl"))
                rows = [json.loads(line) for line in daily.read_text(encoding="utf-8").splitlines()]
                self.assertEqual((rows[0]["id"], len(rows)), (late["id"], 101))
                for kind in ("weekly", "monthly"):
                    report = next(Path(folder, kind).glob("*.txt")).read_text(encoding="utf-8")
                    self.assertIn("开仓请求：1", report)
                    self.assertIn("日志 101 条", report)
            finally:
                peer.close()
                store.close()


class LongSessionDisplayTests(unittest.TestCase):
    def test_fifo_burst_yields_to_tk_and_retains_all_messages(self):
        ui = controller()
        ui.connected = False
        ui.outbox = queue.Queue()
        seen = []
        ui.log = lambda value: seen.append(value)
        ui.handle_result = lambda name, value, error, context: seen.append(value)
        ui.dispatch_pending = Mock()
        for index, kind in enumerate(("log", "snapshot", "log", "disconnect")):
            ui.outbox.put((kind, index, None))
        with patch("app.time.perf_counter", side_effect=[0, .009]):
            ui.poll()
        self.assertEqual(seen, [0])
        ui.root.after.assert_called_once_with(1, ui.poll)
        ui.dispatch_pending.assert_not_called()
        with patch("app.time.perf_counter", return_value=1):
            ui.poll()
        self.assertEqual(seen, [0, 1, 2, 3])
        self.assertTrue(ui.outbox.empty())
        ui.dispatch_pending.assert_called_once()

    def test_hidden_and_visible_log_bursts_retain_latest_lines(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        root.withdraw()
        root.attributes("-alpha", 0)
        root.geometry("300x150+20000+20000")
        ui = App.__new__(App)
        ui.root, ui.log_box = root, tk.Text(root, state="disabled")
        ui.log_box.bind("<Map>", ui._schedule_log_paint)
        ui.visible_log_lines, ui.logs = deque(maxlen=1000), []
        ui._new_log_lines, ui._log_paint_pending = 0, False
        ui.audit_event = Mock()
        for i in range(1500):
            ui.log(f"line {i}")
        self.assertEqual(ui.log_box.get("1.0", "end-1c"), "")
        self.assertFalse(ui._log_paint_pending)
        self.assertEqual(len(ui.visible_log_lines), 1000)
        ui.log_box.pack()
        root.deiconify()
        root.update()
        self.assertEqual(ui.log_box.get("1.0", "end-1c"), "".join(ui.visible_log_lines))
        ui.log("first\nsecond")
        ui.log("third")
        self.assertTrue(ui._log_paint_pending)
        root.update()
        self.assertEqual(ui.log_box.get("1.0", "end-1c"), "".join(ui.visible_log_lines))
        self.assertEqual(ui.audit_event.call_count, 1502)

    def test_history_refresh_handles_edits_and_view_switches(self):
        ui = controller()
        ui.history_cards = Mock()
        ui.history_view = Variable("卡片")
        ui.history_summary, ui.history_range, ui.history_pnl = (Variable("") for _ in range(3))
        ui.history_coverage, ui.history_pnl_label = Variable(""), Widget()
        ui.history_tree = Mock()
        ui.history_tree.get_children.return_value = ()
        ui.history_tree.yview.return_value = (0, 1)
        ui.render_group_table = Mock()
        data = dict(rows=[{"exec_id": "test", "commission": None}], closing_trades={})
        ui.render_history(data)
        ui.render_history(dict(data, api_refresh_error="offline"))
        ui.history_cards.set_data.assert_called_once()
        self.assertIn("offline", ui.history_coverage.get())
        ui.history_view.set("表格")
        ui.render_history(data)
        ui.render_history(data)
        ui.render_group_table.assert_called_once()
        corrected = dict(data, rows=[{"exec_id": "test", "commission": 1.25}])
        ui.render_history(corrected)
        ui.render_history(dict(corrected, closing_trades={"test": {"pnl": 12}}))
        self.assertEqual(ui.history_cards.set_data.call_count, 3)
        self.assertEqual(ui.render_group_table.call_count, 3)
