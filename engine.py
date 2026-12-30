"""本科课余量提醒。专用浏览器只在学校的独立余量查询页中执行查询。"""
from pathlib import Path
from threading import Event, Thread
from queue import Queue, Empty
from urllib.parse import urlsplit
from time import monotonic
import re
import unicodedata

from playwright.sync_api import sync_playwright, Error as BrowserError
import notify
from edge_window import reveal_edge
from seats import ENTRY, QUERY_URL, Tracker, now, quiet, merge, describe, render, uncovered, label

PARSER = Path(__file__).with_name("collector.js").read_text(encoding="utf-8")
HIGHLIGHT = Path(__file__).with_name("highlight.js").read_text(encoding="utf-8")
SHOW_ALERTS = f"alerts => ({HIGHLIGHT})({PARSER}, alerts)"
# Autocomplete may paint a read-only hint behind the editable field.
COURSE_INPUT = ('input:is([placeholder*="课程号"],[title*="课程号"],[aria-label*="课程号"])'
                ':not([readonly]):not(:disabled):not(.tt-hint):not([aria-hidden="true"]):visible')
PAGINATION = re.compile(r"页次\s*:\s*(\d+)\s*/\s*(\d+)(?:\s*,?\s*共计\s*(\d+)\s*条)?")
QUERY_LABEL = re.compile(r"^[\s\ue000-\uf8ff]*查\s*询[\s\ue000-\uf8ff]*$")


class Halt(Exception):
    """Stop immediately. The message is safe to display."""


class ReadFailed(Exception):
    """A temporary failure to read one course."""


def is_query(url):
    u = urlsplit(url)
    expected = urlsplit(QUERY_URL)
    return (u.scheme == expected.scheme and u.netloc.lower() == expected.netloc and
            u.path.rstrip("/") == expected.path.rstrip("/"))


def check_status(status, stage="打开查询页"):
    prefix = f"{stage}（HTTP {status}）"
    if status == 401:
        raise Halt(prefix + "：登录未获确认。请在当前 Edge 窗口检查是否需要重新登录。")
    if status == 403:
        raise Halt(prefix + "：教务系统拒绝了本次请求，已停止。请查看当前页面提示，无需反复登录。")
    if status == 429:
        raise Halt(prefix + "：学校系统限制查询频率，已停止。请稍后再试并调大检查间隔。")
    if status >= 400:
        raise ReadFailed(prefix + "：余量查询页暂不可用。")


def ensure_query(page):
    if page.is_closed():
        raise Halt("专用 Edge 查询页已关闭。请从 MIS 重新进入“选课课堂查询”。")
    if not is_query(page.url):
        if "login" in urlsplit(page.url).path.lower():
            raise Halt("已返回登录页。请在专用 Edge 内登录后打开“选课课堂查询”。")
        raise Halt("请在专用 Edge 打开“课程选课 → 选课 → 选课课堂查询”，并保留这个标签页。")
    if page.locator('input[type="password"]:visible').count():
        raise Halt("登录已失效，请重新登录。")
    if page.locator('input[placeholder*="验证码"]:visible').count():
        raise Halt("页面要求验证，请先在教务系统内手动完成。")


def query_tab(context):
    tabs = [p for p in context.pages if is_query(p.url)]
    if not tabs:
        raise Halt("尚未打开查询页。请在专用 Edge 登录 MIS，手动进入“教务系统 → 课程选课 → 选课 → 选课课堂查询”。")
    if len(tabs) != 1:
        raise Halt("专用 Edge 中有多个“选课课堂查询”标签，请只保留要使用的那一个。")
    ensure_query(tabs[0])
    return tabs[0]


def verify_control(page, control):
    """Only use the visible query or next-page control in the existing search view."""
    ensure_query(page)
    target = control.evaluate("""el => {
        if (el.hasAttribute('formaction')) return el.formAction;
        if (el.form && el.form.action) return el.form.action;
        if (el.tagName === 'A' && el.getAttribute('href') &&
            !el.getAttribute('href').trim().toLowerCase().startsWith('javascript:')) return el.href;
        return location.href;
    }""", timeout=3000)
    if not is_query(target):
        raise Halt("查询控件目标不是独立的课余量查询页，程序已停止。")


def snapshot(page):
    ensure_query(page)
    data = page.evaluate(PARSER)
    if data["problem"]:
        raise Halt(data["problem"])
    footer = page.locator("body").inner_text(timeout=3000)
    info = PAGINATION.search(unicodedata.normalize("NFKC", footer))
    current, total, count = 1, 1, None
    if info:
        current, total = int(info[1]), int(info[2])
        if info[3] is not None:
            count = int(info[3])
    empty = count == 0 or bool(re.search("没有查询到|未查询到|暂无数据|暂无记录|无相关记录|没有相关数据|没有符合条件", footer))
    return data, current, total, count, empty


def wait_results(page, code, expected, statuses, stop, stage):
    deadline = monotonic() + 12
    problem = "未收到新的查询结果，已忽略页面上原有的数据。"
    prev = None
    while monotonic() < deadline and not stop.is_set():
        page.wait_for_timeout(300)
        for status in statuses:
            check_status(status, stage)
        try:
            ensure_query(page)
            if not any(200 <= s < 300 for s in statuses):
                continue
            data, current, pages, count, empty = snapshot(page)
        except BrowserError:
            continue
        rows = data["rows"]
        if empty and not rows:
            problem = "查询结果为空，请核对课号、开课学期和开放时间。"
        elif not data["recognized"]:
            problem = "未识别“课堂”和“本科生课余量”表头，请确认是否开放。"
        elif not rows:
            problem = "已找到余量表，无法识别课堂编号。"
        elif any(row["code"] != code for row in rows):
            problem = "查询结果含其他课号，精确筛选未生效。"
        elif current != expected or pages < expected:
            problem = f"未能切换到第 {expected} 页。"
        else:
            sig = (rows, current, pages, count)
            if prev == sig:
                return rows, pages, count
            prev = sig
            continue
        prev = None
        if empty and not rows:
            break
    raise ReadFailed(problem)


def query_course(page, code, stop_event):
    """Use the signed-in tab itself. No browser handoff, replay, or forced reload."""
    if stop_event.is_set():
        return []
    stage = code + " · 查询"
    statuses = []
    requests = set()

    def track(req):
        if (req.resource_type in ("document", "fetch", "xhr") and is_query(req.url)
                and req.frame == page.main_frame):
            requests.add(req)

    def record(response):
        if response.request in requests:
            statuses.append(response.status)

    def query_click(control, number):
        nonlocal stage
        stage = code + (" · 查询" if number == 1 else f" · 查询第 {number} 页")
        verify_control(page, control)
        statuses.clear()
        requests.clear()
        page.on("request", track)
        page.on("response", record)
        try:
            control.click(timeout=12000)
            return wait_results(page, code, number, statuses, stop_event, stage)
        finally:
            page.remove_listener("response", record)
            page.remove_listener("request", track)

    try:
        ensure_query(page)
        box = page.locator(COURSE_INPUT)
        if box.count() != 1:
            box = page.locator('input.tt-input[placeholder*="课程号"]:visible:not([readonly]):not(:disabled)')
        if box.count() != 1:
            initial = page.evaluate(PARSER)
            if initial["problem"]:
                raise Halt(initial["problem"])
            raise Halt(code + " · 未找到课程号输入框，请确认当前页为“选课课堂查询”。")
        button = page.get_by_role("button", name=QUERY_LABEL)
        if button.count() != 1:
            button = page.locator("button:visible,a:visible").filter(has_text=QUERY_LABEL)
        if button.count() != 1:
            raise Halt(code + " · 未找到唯一的“查询”按钮。")
        box.fill(code, timeout=4000)
        if stop_event.is_set():
            return []
        rows, pages, count = query_click(button, 1)
        if pages > 30:
            raise ReadFailed("单门课的页数异常，请核对精确匹配结果。")
        for number in range(2, pages + 1):
            if stop_event.is_set():
                return []
            ensure_query(page)
            link = page.locator("a:visible,button:visible").filter(has_text=re.compile(r"下一页"))
            if link.count() != 1:
                raise ReadFailed(f"未找到查询结果第 {number} 页的入口。")
            extra, total, reported = query_click(link, number)
            if total != pages or reported != count:
                raise ReadFailed("翻页时记录数量发生变化，请重新检查。")
            rows.extend(extra)
        if count is not None and len(rows) != count:
            raise ReadFailed(f"网页显示 {count} 条，程序只解析到 {len(rows)} 条，请检查课堂格式。")
        return rows
    except BrowserError:
        for status in statuses:
            check_status(status, stage)
        if page.is_closed() or not is_query(page.url):
            raise Halt(stage + "：查询页被关闭或已跳转，请查看专用 Edge。") from None
        raise ReadFailed("查询页面未能更新，请查看专用 Edge 里的网页提示。") from None


class Monitor(Thread):
    def __init__(self, emit):
        super().__init__(daemon=True)
        self.emit = emit
        self.stop_event = Event()
        self.commands = Queue()

    def shutdown(self):
        self.stop_event.set()

    def begin(self, targets, token, interval, nightly, *, show_edge=True):
        self.commands.put((targets, token, interval, nightly, show_edge))

    def run(self):
        try:
            with sync_playwright() as pw:
                self.start_browser(pw)
        except Halt as exc:
            self.emit("error", str(exc))
        except Exception as exc:
            if not self.stop_event.is_set():
                self.emit("error", f"浏览器或后台程序异常（{type(exc).__name__}）。请检查 Edge 后重试。")
        finally:
            self.emit("idle", "")

    def start_browser(self, pw):
        stop = self.stop_event
        self.emit("log", "正在打开 mis.bjtu.edu.cn。请自行登录 MIS 并进入教务系统。")
        browser = pw.chromium.launch(channel="msedge", headless=False)
        try:
            context = browser.new_context(no_viewport=True)
            page = context.new_page()
            try:
                opened = page.goto(ENTRY, wait_until="domcontentloaded", timeout=30000)
                if opened and opened.status >= 400:
                    self.emit("log", f"MIS 入口返回 HTTP {opened.status}，请查看浏览器提示。")
            except BrowserError:
                self.emit("log", "MIS 入口加载较慢，请在专用 Edge 中确认。")
            if not stop.is_set():
                self.emit("ready", "请手动进入“教务系统 → 课程选课 → 选课 → 选课课堂查询”，再回到这里点「检查余量」。")
            while not stop.is_set():
                if not context.pages:
                    raise Halt("已关闭专用 Edge。")
                # MIS may open a new tab and close the original during sign-in.
                anchor = context.pages[0]
                try:
                    anchor.wait_for_timeout(200)
                except BrowserError:
                    if anchor.is_closed():
                        continue
                    raise
                try:
                    targets, token, interval, nightly, show_edge = self.commands.get_nowait()
                except Empty:
                    continue
                try:
                    if nightly and quiet(now()):
                        raise Halt("当前处于夜间暂停时间，请于北京时间 09:00 后启动。")
                    tab = query_tab(context)
                    self.emit("log", "正在已登录的查询页逐门检查本科生余量。")
                    pages = [(tab, code) for code in dict.fromkeys(t[0] for t in targets)]
                    first = self.collect(pages, targets)
                    if stop.is_set():
                        return
                    missing = uncovered(targets, first)
                    invalid = [label(k) for k, n in first.items() if n is None]
                    if missing or invalid:
                        raise Halt("尚未确认 " + "、".join(dict.fromkeys(missing + invalid)) + "。请查看上方逐门记录。")
                    if token is None:
                        self.emit("log", describe(first))
                        self.emit("ready", f"试查成功，共 {len(first)} 个课堂。未发送微信，尚未开始监控。")
                        continue
                except (Halt, ReadFailed, BrowserError) as exc:
                    error = str(exc) if isinstance(exc, (Halt, ReadFailed)) else "网页状态变化，请查看专用 Edge。"
                    self.emit("ready", error)
                    continue
                self.emit("active", f"后台运行中，每轮间隔 {interval} 秒。请保持专用 Edge 打开，可以最小化。")
                self.loop(pages, targets, token, interval, nightly, first, show_edge=show_edge)
                if not stop.is_set():
                    self.emit("ready", "监控已停。专用 Edge 仍保留，请在该窗口查看提示。")
        finally:
            if browser.is_connected():
                browser.close()

    def collect(self, pages, targets):
        rows = []
        for page, code in pages:
            if self.stop_event.is_set():
                break
            try:
                data = query_course(page, code, self.stop_event)
            except ReadFailed as exc:
                self.emit("log", f"{code}　{exc}")
                continue
            rows.extend(data)
            subset = [t for t in targets if t[0] == code]
            values = merge(data, subset)
            unknown = [label(k) for k, n in values.items() if n is None]
            if unknown:
                self.emit("log", "本科生课余量缺失或有冲突：" + "、".join(unknown))
            elif uncovered(subset, values):
                self.emit("log", f"{code}　未找到指定课堂，请核对课序号。")
            else:
                available = sum(n > 0 for n in values.values())
                self.emit("log", f"{code}　读到 {len(values)} 个课堂，其中 {available} 个有本科名额。")
        return merge(rows, targets)

    def show_available(self, page, alerts):
        # Only the original query tab, on its Playwright thread. Never navigate
        # or submit another search just to show results from an earlier page.
        try:
            ensure_query(page)
            if self.stop_event.is_set():
                return
            foreground = reveal_edge(page)
            if not foreground:
                self.emit("log", "未能确认专用 Edge 已在前台，请从任务栏打开查询页。")
            ensure_query(page)
            items = [dict(code=code, section=section, seats=n)
                     for (code, section), n in sorted(alerts.items())]
            if not page.evaluate(SHOW_ALERTS, items):
                self.emit("log", "当前页面无法标记空位，请查看运行记录。")
        except Halt as exc:
            self.emit("log", str(exc))
        except Exception as exc:
            # An optional browser effect must not suppress the WeChat alert.
            self.emit("log", f"Edge 提醒未完成（{type(exc).__name__}），请查看运行记录。")

    def loop(self, pages, targets, token, interval, nightly, first, *, show_edge=True):
        tracker = Tracker()
        # The desktop popup and Edge share one local alert per round, even
        # when PushPlus must retry on later rounds.
        local = Tracker()
        stop = self.stop_event
        known = set(first)
        failures = push_failures = 0
        paused = False
        try:
            while not stop.is_set():
                if nightly and quiet(now()):
                    if not paused:
                        self.emit("night", "夜间暂停中，北京时间 09:00 后恢复。")
                        paused = True
                    first = None
                    stop.wait(30)
                    continue
                if paused:
                    paused = False
                    self.emit("active", "恢复后台查询。")
                try:
                    values = first if first is not None else self.collect(pages, targets)
                    first = None
                except ReadFailed:
                    values = {}
                if stop.is_set():
                    break
                missing = uncovered(targets, values)
                known.update(k for k, n in values.items() if n is not None)
                missing.extend(label(k) for k in sorted(known) if values.get(k) is None
                               and k[0] not in missing and label(k) not in missing)
                if missing:
                    failures += 1
                    self.emit("log", f"第 {failures} 次读取不完整，未确认 " + "、".join(missing))
                else:
                    failures = 0
                if values:
                    self.emit("log", describe(values))
                local_alerts = local.observe(values)
                if local_alerts and not stop.is_set():
                    self.emit("desktop", local_alerts)
                    local.accept(local_alerts)
                    if show_edge and pages and not stop.is_set():
                        self.show_available(pages[0][0], local_alerts)
                alerts = tracker.observe(values)
                if alerts and not stop.is_set():
                    try:
                        notify.send(token, *render(alerts))
                    except notify.PushError as exc:
                        push_failures += 1
                        if not exc.retryable or push_failures >= 3:
                            self.emit("error", f"已停止。{exc}")
                            return
                        self.emit("log", f"{exc} 下次确认仍有余量后重试。")
                    else:
                        tracker.accept(alerts)
                        push_failures = 0
                        self.emit("log", "PushPlus 已受理余量通知，请在微信查收。")
                if failures >= 3:
                    raise Halt("连续三轮未能读全目标课程，请检查登录状态、表格和分页。")
                stop.wait(min(interval * (2 ** failures), max(900, interval)))
        except Halt as exc:
            self.emit("error", f"监控中断。{exc}")
            if not stop.is_set():
                try:
                    notify.send(token, "课余量监控已停止", str(exc))
                except notify.PushError as error:
                    self.emit("log", f"未能确认中断通知。{error}")
