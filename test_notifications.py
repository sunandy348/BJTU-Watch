"""离线测试。运行 python -m unittest -v test_notifications，不打开浏览器或发送消息。"""
import unittest
from unittest.mock import Mock, patch

import engine
from desktop import position
from notify import PushError


A = ("CS101", "01")
B = ("CS101", "02")
C = ("MA102", "01")


class PlacementTests(unittest.TestCase):
    def test_uses_bottom_right_of_work_area(self):
        # A bottom taskbar leaves the first 1032 pixels of a 1080p screen available.
        self.assertEqual(position((0, 0, 1920, 1032), 360, 180), (1544, 836))
        self.assertEqual(position((0, 0, 1872, 1080), 360, 180), (1496, 884))

    def test_top_and_left_stay_in_view_on_small_desktops(self):
        self.assertEqual(position((10, 30, 355, 212), 342, 180), (10, 30))


class NotificationTests(unittest.TestCase):
    def play(self, snapshots, failures=(), *, show_edge=True, tab_url=engine.QUERY_URL,
             foreground=True):
        """按轮次输入模拟结果，验证桌面、浏览器与微信提醒。"""
        self.popups, self.pushes, self.errors, self.order = [], [], [], []
        attempts = iter(failures)

        def emit(kind, value):
            if kind == "desktop":
                self.popups.append(value)
                self.order.append("desktop")
            elif kind == "error":
                self.errors.append(value)
                self.order.append("error")

        def send(token, title, content):
            self.order.append("wechat")
            self.pushes.append(content)
            failure = next(attempts, None)
            if failure:
                raise failure

        monitor = engine.Monitor(emit)
        monitor.collect = Mock(side_effect=snapshots[1:])
        self.page = Mock(url=tab_url)
        self.page.is_closed.return_value = False
        self.page.locator.return_value.count.return_value = 0
        remaining = len(snapshots)

        def advance(seconds):
            nonlocal remaining
            remaining -= 1
            if remaining == 0:
                monitor.shutdown()

        targets = list(snapshots[0])
        pages = [(self.page, code) for code in dict.fromkeys(t[0] for t in targets)]
        with patch.object(monitor.stop_event, "wait", advance), \
                patch.object(engine, "reveal_edge", return_value=foreground) as self.reveal, \
                patch.object(engine.notify, "send", side_effect=send):
            monitor.loop(pages, targets, "offline", 60, False, snapshots[0], show_edge=show_edge)

    def test_first_available_batches_sections_before_push(self):
        self.play([{A: 2, B: 0, C: 1}, {A: 1, B: 3, C: 1}])
        self.assertEqual(self.order, ["desktop", "wechat", "desktop", "wechat"])
        self.assertEqual(self.popups, [{A: 2, C: 1}, {B: 3}])
        self.assertIsNot(self.popups[0], self.popups[1])
        self.assertIn("CS101", self.pushes[0])
        self.assertIn("MA102", self.pushes[0])
        self.assertNotIn("MA102", self.pushes[1])
        self.assertEqual(self.reveal.call_count, 2)
        self.assertEqual(self.page.evaluate.call_args_list[0].args, (engine.SHOW_ALERTS, [
            dict(code="CS101", section="01", seats=2), dict(code="MA102", section="01", seats=1)]))
        self.page.evaluate.assert_called_with(engine.SHOW_ALERTS, [
            dict(code="CS101", section="02", seats=3)])

    def test_no_alert_for_full_unknown_or_absent_rows(self):
        self.play([{A: 0}, {A: None}, {}, {A: 0}])
        self.assertEqual(self.order, [])
        self.reveal.assert_not_called()

    def test_only_confirmed_full_resets_availability(self):
        self.play([{A: 0}, {A: 1}, {A: 3}, {}, {A: None}, {A: 1}, {A: 0}, {A: 2}])
        self.assertEqual(self.popups, [{A: 1}, {A: 2}])
        self.assertEqual(len(self.pushes), 2)
        self.assertEqual(self.reveal.call_count, 2)

    def test_failed_push_retries_without_repeating_popup(self):
        self.play([{A: 1}, {A: 2}, {A: 3}], [PushError("暂时离线", retryable=True)])
        self.assertEqual(self.order, ["desktop", "wechat", "wechat"])
        self.assertEqual(self.popups, [{A: 1}])
        self.reveal.assert_called_once_with(self.page)

    def test_edge_opt_out_preserves_other_alerts(self):
        self.play([{A: 1}], show_edge=False)
        self.assertEqual(self.order, ["desktop", "wechat"])
        self.reveal.assert_not_called()
        self.page.evaluate.assert_not_called()

    def test_never_reveal_or_modify_a_different_page(self):
        self.play([{A: 1}], tab_url=engine.ENTRY)
        self.assertEqual(self.order, ["desktop", "wechat"])
        self.reveal.assert_not_called()
        self.page.evaluate.assert_not_called()

    def test_foreground_denied_still_marks_and_sends(self):
        self.play([{A: 1}], foreground=False)
        self.assertEqual(self.order, ["desktop", "wechat"])
        self.page.evaluate.assert_called_once()

    def test_window_error_does_not_block_notifications(self):
        with patch.object(engine, "ensure_query", side_effect=engine.BrowserError("tab closed")):
            self.play([{A: 1}])
        self.assertEqual(self.order, ["desktop", "wechat"])
        self.page.evaluate.assert_not_called()

    def test_push_retry_does_not_hide_newly_available_section(self):
        self.play([{A: 1, B: 0}, {A: 2, B: 1}], [PushError("暂时离线", retryable=True)])
        self.assertEqual(self.popups, [{A: 1}, {B: 1}])
        self.assertEqual(len(self.pushes), 2)

    def test_permanent_push_error_still_shows_local_alert(self):
        self.play([{A: 4}, {A: 4}], [PushError("令牌无效")])
        self.assertEqual(self.order, ["desktop", "wechat", "error"])
        self.assertEqual(self.popups, [{A: 4}])


if __name__ == "__main__":
    unittest.main()
