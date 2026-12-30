"""Offline smoke test. Never opens the real site or sends a notification."""
import ssl
from threading import Event
from playwright.sync_api import sync_playwright
from engine import (PARSER, SHOW_ALERTS, COURSE_INPUT, QUERY_LABEL, query_tab, query_course,
                    Halt, ENTRY, QUERY_URL, is_query)
from seats import DEFAULT, parse_targets, Tracker, merge, demo
from notify import validate_token


def run():
    ssl.create_default_context()
    assert validate_token("local-token-for-testing")
    t = parse_targets(DEFAULT)
    assert [x[0] for x in t] == ["A124011B", "A121063B"]
    assert "A121063B" in demo(t)[1]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True,
                                     args=["--disable-background-networking"])
        try:
            ctx = browser.new_context(offline=True, service_workers="block")
            ctx.route("**/*", lambda r: r.abort())
            page = ctx.new_page()
            page.set_content("""<table><tr><th>课程号</th><th>课序号</th><th>课余量</th>
                <th>本科生课余量</th></tr>
                <tr><td>A124011B</td><td>01</td><td>9</td><td id="n">0</td></tr>
                <tr><td>A124011B</td><td>02</td><td>9</td><td>0</td></tr>
                <tr><td>A121063B</td><td>05</td><td>9</td><td>1</td></tr></table>""")
            tracker = Tracker()
            for n, count in [(0, 1), (1, 1), (3, 0), ("—", 0), (1, 0), (0, 0), (1, 1)]:
                page.locator("#n").evaluate("(el,n)=>el.textContent=n", n)
                found = merge(page.evaluate(PARSER)["rows"], t)
                assert len(found) == 3
                pending = tracker.observe(found)
                assert len(pending) == count
                tracker.accept(pending)
            page.set_content("""<input placeholder="课程号|名 [精确匹配]" readonly class="tt-hint">
                <input class="tt-input" placeholder="课程号|名 [精确匹配]">
                <button>查询</button><button>提交</button>
                <table><tr><th>课堂</th><th>本科生<br>课余量</th><th>研究生课余量</th></tr>
                <tr><td>[本] A121063B 游泳 01 体育部</td><td>0</td><td>9</td></tr>
                <tr><td>[本] A124009B 示例 03 体育部</td><td>2</td><td>0</td></tr></table>""")
            assert page.locator(COURSE_INPUT).count() == 1
            assert page.get_by_role("button", name=QUERY_LABEL).count() == 1
            assert page.evaluate(PARSER)["rows"] == [
                dict(code="A121063B", section="01", seats=0),
                dict(code="A124009B", section="03", seats=2)]
            # Highlight only the matching open section. A previous query's
            # result must be clearly separate and never alter the school table.
            before = page.content()
            assert page.evaluate(SHOW_ALERTS, [
                dict(code="A121063B", section="01", seats=1),  # already full
                dict(code="A124009B", section="03", seats=2),
                dict(code="A124009B", section="3", seats=1),
                dict(code="A121063B", section="02", seats=4)])
            assert page.locator("tr").evaluate_all(
                "rows => rows.map(row => row.getAnimations().length)") == [0, 0, 1]
            panel = page.locator("#bjtu-watch-alert")
            assert panel.locator("li").all_text_contents() == [
                "A124009B 3 班余 1 人", "A121063B 02 班余 4 人"]
            assert page.evaluate(PARSER)["rows"][1]["seats"] == 2
            panel.get_by_role("button", name="关闭提醒").click(timeout=3000)
            assert not page.evaluate("document.getAnimations().length")
            assert page.content() == before
            # Offline browser: all navigation is intercepted and served locally.
            form = """<form method="post"><input name="course" placeholder="课程号">
                      <button>查询</button></form>"""
            fixture = form + """<table><tr><th>课堂</th><th>本科生课余量</th></tr>
                <tr><td>[本] A121063B 游泳 01 体育部</td><td>0</td></tr></table>"""
            calls = []
            def respond(route):
                calls.append(route.request.method)
                route.fulfill(status=403 if len(calls) == 3 else 200,
                              content_type="text/html; charset=utf-8", body=fixture)
            assert ENTRY == "https://mis.bjtu.edu.cn/" and not is_query(ENTRY)
            assert is_query(QUERY_URL) and not is_query(QUERY_URL.replace("remains", "selects"))
            portal = page
            portal.route(ENTRY, lambda route: route.fulfill(content_type="text/html", body="MIS"))
            portal.goto(ENTRY)
            try:
                query_tab(ctx)
            except Halt as exc:
                assert "MIS" in str(exc)
            else:
                raise AssertionError("MIS is not a course query page")
            page = ctx.new_page()
            page.route(QUERY_URL, respond)
            page.goto(QUERY_URL)
            assert portal.url == ENTRY and query_tab(ctx) is page
            portal.close()
            assert query_tab(ctx) is page
            assert query_course(page, "A121063B", Event()) == [
                dict(code="A121063B", section="01", seats=0)]
            try:
                query_course(page, "A121063B", Event())
            except Halt as exc:
                assert "403" in str(exc) and "A121063B" in str(exc)
            else:
                raise AssertionError("HTTP 403 did not stop the query")
            assert calls == ["GET", "POST", "POST"]
        finally:
            browser.close()


if __name__ == "__main__":
    run()
    print("Offline checks passed")
