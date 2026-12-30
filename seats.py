"""课堂余量判断。课程号按字符串匹配，课序号保留前导零。"""
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
import re
from unicodedata import normalize

DEFAULT = "A124011B\nA121063B"
ZONE = timezone(timedelta(hours=8))
ENTRY = "https://mis.bjtu.edu.cn/"
# 仅用于识别用户手动打开的查询页，不作为启动地址。
QUERY_URL = "https://aa.bjtu.edu.cn/course_selection/courseselecttask/remains/"


def now():
    return datetime.now(ZONE)


def quiet(at):
    return at.hour < 9 or (at.hour, at.minute) >= (22, 30)


def parse_targets(text):
    result = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = normalize("NFKC", line).strip().upper()
        if not line:
            continue
        fields = re.split(r"[,、\s]+", line)
        if not (1 <= len(fields) <= 2 and all(
                re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,31}", f) for f in fields)):
            raise ValueError(f"第 {n} 行格式有误。请填课程号，或用空格隔开课程号和课序号。")
        code, group = fields[0], fields[1] if len(fields) > 1 else ""
        if not group:
            result[code] = set()
        elif code not in result or result[code]:
            result.setdefault(code, set()).add(group)
    if not result:
        raise ValueError("请至少填写一个课程号。")
    return [(code, group) for code, groups in result.items() for group in sorted(groups or {""})]


def label(target):
    code, group = target
    return (code + " " + group).strip()


def matches(target, key):
    return target[0] == key[0] and (not target[1] or target[1] == key[1])


def merge(rows, targets):
    values = {}
    for row in rows:
        key = row["code"], row["section"]
        if not any(matches(t, key) for t in targets):
            continue
        n = row["seats"]
        if type(n) is not int or not 0 <= n < 1000000:
            n = None
        if key in values and values[key] != n:
            n = None
        values[key] = n
    return values


def uncovered(targets, values):
    return [label(t) for t in targets if not any(
        matches(t, k) and n is not None for k, n in values.items())]


def describe(values):
    return "，".join(f"{label(k)} " + ("余量不明" if n is None else
                                f"余 {n} 人" if n > 0 else "已满")
                    for k, n in sorted(values.items())) or "未读到目标课堂"


@dataclass
class Tracker:
    # 仅在本次监控中记忆。通知未受理时，下一轮须再次见到正数才会重试。
    previous: dict = field(default_factory=dict)

    def observe(self, values):
        alerts = {}
        for k, n in values.items():
            if n is None:
                continue
            if n > 0 and self.previous.get(k, 0) == 0:
                alerts[k] = n
            else:
                self.previous[k] = n
        return alerts

    def accept(self, alerts):
        self.previous.update(alerts)


def render(alerts):
    title = "课余量 · " + (next(iter(alerts))[0] if len(alerts) == 1 else f"{len(alerts)} 个课堂有名额")
    lines = [f"{code}  {group} 班  余 {n} 人" for (code, group), n in sorted(alerts.items())]
    content = "\n".join(lines + [now().strftime("%m-%d %H:%M:%S 北京时间"),
                                 "请在教务系统确认选课限制和最新余量。"])
    return title, content


def demo(targets):
    # 离线模拟走与实际监控相同的匹配、状态判断和消息渲染流程。
    tracker = Tracker()
    for n in (0, 1):
        rows = [{"code": code, "section": group or "01", "seats": n}
                for code, group in targets]
        alerts = tracker.observe(merge(rows, targets))
    return render(alerts)
