"""Build an iCalendar feed and a Markdown view from the same approved schedule."""
from datetime import datetime, time, timezone
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from checkin import ONE_DAY, ZONE
from pages import NAV, raw_link
from reports import document, header, row

CONFIG = Path(__file__).resolve().parents[1] / "events.json"


def fold(line):
    """RFC 5545 physical lines contain at most 75 octets, including continuation space."""
    chunks, part = [], b""
    for char in line:
        code = char.encode("utf-8")
        if len(part) + len(code) > 75:
            chunks.append(part.decode("utf-8"))
            part = b" "
        part += code
    return "\r\n".join([*chunks, part.decode("utf-8")])


def stamp(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def parse_time(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Event time needs an explicit UTC offset.")
    return value.astimezone(ZONE)


def custom_event(item):
    start, end, changed = (parse_time(item[k]) for k in ("start", "end", "updated"))
    key, title = item["id"], item["title"]
    if (not re.fullmatch("[a-z0-9-]{1,50}", key) or start >= end or
            not re.fullmatch(r"[^\\|<>\[\]`*\r\n]{1,90}", title) or
            type(item["revision"]) is not int or item["revision"] < 0):
        raise ValueError("Check event id, title, time and revision.")
    for field in ("url", "replay"):
        link = item.get(field, "")
        if field == "replay" and not link:
            continue
        address = urlsplit(link)
        if (address.scheme != "https" or not address.hostname or address.username is not None or
                re.search(r"[\s\x00-\x1f\\()<>|]", link)):
            raise ValueError("Event URLs must be plain HTTPS URLs.")
    return dict(item, begin=start, finish=end, change=changed, timed=True)


def schedule(root, period, trial, custom):
    def boundary(key, title, day):
        return dict(id=key, title=title, url=root, begin=datetime.combine(day, time.min, ZONE),
                    finish=datetime.combine(day + ONE_DAY, time.min, ZONE), timed=False,
                    change=datetime(2026, 12, 29, tzinfo=ZONE), revision=0)

    events = [boundary("trial-end", "开营前体验最后一天", trial.end),
              boundary("start", "PQC 正式共学第一天", period.start),
              boundary("end", "PQC 正式共学最后一天", period.end)]
    events.extend(custom_event(item) for item in custom)
    if len({e["id"] for e in events}) != len(events):
        raise ValueError("Event IDs must be unique.")
    return sorted(events, key=lambda e: e["begin"])


def icalendar(events):
    parts = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Genesis Kaitian//PQC Study 2027//ZH",
             "CALSCALE:GREGORIAN", "X-WR-CALNAME:PQC 共学 2027"]
    for e in events:
        title = e["title"].replace(",", r"\,").replace(";", r"\;")
        parts.extend(["BEGIN:VEVENT", f'UID:pqc-2027-{e["id"]}@genesis-kaitian.github.io',
                      "DTSTAMP:" + stamp(e["change"]), f'SEQUENCE:{e["revision"]}', "SUMMARY:" + title,
                      "TRANSP:TRANSPARENT", "URL:" + e["url"]])
        for field, dt in (("DTSTART", e["begin"]), ("DTEND", e["finish"])):
            parts.append(field + (":" + stamp(dt) if e["timed"] else dt.strftime(";VALUE=DATE:%Y%m%d")))
        if e.get("cancelled"):
            parts.append("STATUS:CANCELLED")
        parts.append("END:VEVENT")
    parts.append("END:VCALENDAR")
    return "".join(fold(p) + "\r\n" for p in parts)


def calendar_files(files, root, today, period, trial):
    events = schedule(root, period, trial, json.loads(CONFIG.read_text(encoding="utf-8")))
    path = "reports/community/events.ics"
    files[path] = icalendar(events)
    lines = ["# 活动中心", "", NAV, "",
             "[报名与打卡](../../README.md)　·　[愿望清单](wishes.md)　·　[建议和交流](../../COMMUNITY.md)　·　"
             f"[下载日历]({root}/raw/refs/heads/main/{path})", "",
             "共学日期按北京时间展示。分享会等活动确认后，会在这里补充时间、活动帖和回放。", "",
             *header(["北京时间", "活动", "状态", "回放"])]
    for e in events:
        start, end = e["begin"], e["finish"]
        label = f"{start:%Y-%m-%d %H:%M} – {end:%m-%d %H:%M}" if e["timed"] else f"{start:%Y-%m-%d}"
        status = ("已取消" if e.get("cancelled") else "已结束" if (end.date() <= today and
                  (end.time() == time.min or end.date() < today)) else "即将到来" if start.date() > today else "本日")
        replay = f'[回看]({e["replay"]})' if e.get("replay") else "—"
        lines.append(row([label, f'[{e["title"]}]({e["url"]})', status, replay]))
    lines.extend(["", "## 添加到日历", "",
                  "单次导入可下载上方的日历文件。想持续接收更新，请在日历应用中选择「通过网址订阅」，粘贴下面的地址。"
                  "同步间隔由日历应用决定。", "", "```text", raw_link(root, path), "```"])
    files["reports/community/events.md"] = document(lines)
