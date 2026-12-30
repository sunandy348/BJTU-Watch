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
    def play(self, snapshots, failures=()):
        """按轮次输入模拟结果，用事件顺序验证桌面与微信两条通知路径。"""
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
        remaining = len(snapshots)

        def advance(seconds):
            nonlocal remaining
            remaining -= 1
            if remaining == 0:
                monitor.shutdown()

        targets = list(snapshots[0])
        with patch.object(monitor.stop_event, "wait", advance), \
                patch.object(engine.notify, "send", side_effect=send):
            monitor.loop([], targets, "offline", 60, False, snapshots[0])

    def test_first_available_batches_sections_before_push(self):
        self.play([{A: 2, B: 0, C: 1}, {A: 1, B: 3, C: 1}])
        self.assertEqual(self.order, ["desktop", "wechat", "desktop", "wechat"])
        self.assertEqual(self.popups, [{A: 2, C: 1}, {B: 3}])
        self.assertIsNot(self.popups[0], self.popups[1])
        self.assertIn("CS101", self.pushes[0])
        self.assertIn("MA102", self.pushes[0])
        self.assertNotIn("MA102", self.pushes[1])

    def test_no_alert_for_full_unknown_or_absent_rows(self):
        self.play([{A: 0}, {A: None}, {}, {A: 0}])
        self.assertEqual(self.order, [])

    def test_only_confirmed_full_resets_availability(self):
        self.play([{A: 0}, {A: 1}, {A: 3}, {}, {A: None}, {A: 1}, {A: 0}, {A: 2}])
        self.assertEqual(self.popups, [{A: 1}, {A: 2}])
        self.assertEqual(len(self.pushes), 2)

    def test_failed_push_retries_without_repeating_popup(self):
        self.play([{A: 1}, {A: 2}, {A: 3}], [PushError("暂时离线", retryable=True)])
        self.assertEqual(self.order, ["desktop", "wechat", "wechat"])
        self.assertEqual(self.popups, [{A: 1}])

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
