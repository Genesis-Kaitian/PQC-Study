"""Rebuild the PQC journal index from GitHub. Only explicit public titles can be copied to the index."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import subprocess
from zoneinfo import ZoneInfo


ZONE = ZoneInfo("Asia/Shanghai")
ONE_DAY = timedelta(days=1)
START = date(2027, 1, 10)
END = date(2027, 3, 10)
TRIAL_START = date(2026, 12, 27)
FIRST_FIELD = "### 首次打卡"
MARKER = re.compile(r"^(?:#{1,6}[ \t]*)?(?:打卡|✅)(?=$|[\s:：])(?:[ \t]*[:：])?")
# Only the first line of an explicit "打卡｜公开标题" may be copied to Git.
PUBLIC_TITLE = re.compile(r"(?:#[ \t]*)?打卡[ \t]*[｜|][ \t]*(.+)")
TITLE_TEXT = re.compile(r"[一-鿿A-Za-z0-9 ？，。！：、（）《》“”·+?!-]{1,36}")
LOGIN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*")


@dataclass(frozen=True)
class Entry:
    day: date
    time: datetime
    comment: int
    url: str
    kind: str
    # Only public notes with reactions need a second API request.
    node: str = ""


@dataclass
class Learner:
    login: str
    number: int
    days: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)

    def add(self, item):
        previous = self.days.get(item.day)
        if previous is None or (item.time, item.comment) > (previous.time, previous.comment):
            self.days[item.day] = item
        if item.kind:
            self.notes.append(item)


@dataclass
class Period:
    name: str
    start: date
    end: date
    learners: dict = field(default_factory=dict)
    journals: dict = field(default_factory=dict)

    @property
    def dates(self):
        return [self.start + ONE_DAY * i for i in range((self.end - self.start).days + 1)]

    def members(self):
        return sorted(self.learners, key=lambda uid: self.learners[uid].login.casefold())


def parse(body, first=False):
    """Return None for conversation, '' for attendance only, or a safe link label."""
    text = (body or "").strip()
    if first:
        heading, _, text = text.partition("\n")
        if heading.strip() != FIRST_FIELD:
            return None
        text = text.strip()
        if not text or text == "_No response_":
            return None
    if not text:
        return None
    titled = PUBLIC_TITLE.fullmatch(text.splitlines()[0])
    if titled:
        title = titled[1].strip()
        if TITLE_TEXT.fullmatch(title):
            return title
        return "学习笔记"
    match = MARKER.match(text)
    if not match and not first:
        return None
    # A new form can also contain just a note instead of the prefilled marker.
    note = text[match.end():].strip() if match else text
    if not note:
        return ""
    if "![" in note or "<img " in note.lower():
        return "图片笔记"
    if "https://" in note.lower() or "http://" in note.lower():
        return "附链接的笔记"
    return "学习笔记"


def collect(issues, comments, root, today):
    official = Period("学习档案", START, END)
    trial = Period("测试档案", TRIAL_START, START - ONE_DAY)
    journals = {}

    def add(raw, number, first=False):
        if number not in journals:
            return
        period, uid = journals[number]
        author = raw.get("user") or {}
        if author.get("type") != "User" or author.get("id") != uid:
            return
        posted = datetime.fromisoformat(raw["created_at"].replace("Z", "+00:00")).astimezone(ZONE)
        day = posted.date()
        if not period.start <= day <= min(period.end, today):
            return
        kind = parse(raw.get("body"), first)
        if kind is None:
            return
        ident = 0 if first else int(raw["id"])
        url = f"{root}/issues/{number}" + (f"#issuecomment-{ident}" if ident else "")
        total = (raw.get("reactions") or {}).get("total_count")
        has_reactions = total != 0
        if kind and total and not raw.get("node_id"):
            raise RuntimeError("Missing GitHub node ID for a note with reactions. Retry this build.")
        node = raw.get("node_id") if kind and has_reactions else ""
        period.learners[uid].add(Entry(day, posted, ident, url, kind, node or ""))

    # Multiple journals from the same account share a history; link to the oldest one.
    for issue in sorted(issues, key=lambda x: int(x["number"])):
        author = issue.get("user") or {}
        if "pull_request" in issue or author.get("type") != "User":
            continue
        if not LOGIN.fullmatch(author.get("login") or "") or not author.get("id"):
            continue
        for period in (official, trial):
            if (issue.get("title") or "").strip().startswith(f"【{period.name}】"):
                uid, number = int(author["id"]), int(issue["number"])
                journals[number] = (period, uid)
                period.journals[number] = uid
                period.learners.setdefault(uid, Learner(author["login"], number))
                add(issue, number, first=True)
                break

    seen = set()
    for comment in comments:
        cid = int(comment["id"])
        if cid in seen:
            continue
        seen.add(cid)
        add(comment, int(comment["issue_url"].rstrip("/").rsplit("/", 1)[-1]))
    for period in (official, trial):
        for learner in period.learners.values():
            learner.notes.sort(key=lambda n: (n.time, n.comment), reverse=True)
    return official, trial


def streaks(days, today, end):
    """A current streak survives until today's check-in window closes."""
    last = None
    run = best = 0
    for day in sorted(days):
        run = run + 1 if last and last + ONE_DAY == day else 1
        best = max(best, run)
        last = day
    cut = end if today > end else today - ONE_DAY
    return (run if last and last >= cut else 0), best


def fetch(repo, path):
    # Limit fields at the CLI boundary. Never pass titles or Markdown to the shell.
    query = "repos/" + repo + "/issues" + path
    cmd = ["gh", "api", "--paginate", query, "--jq",
           ".[] | {id, node_id, number, issue_url, title, body, created_at, updated_at,"
           " comments, state, labels: [(.labels // [])[] | .name],"
           " reactions: {total_count: .reactions.total_count}, user: "
           "{id: .user.id, login: .user.login, type: .user.type}, pull_request} | "
           "if .pull_request == null then del(.pull_request) else . end | @json"]
    result = subprocess.run(cmd, check=True, capture_output=True, encoding="utf-8")
    for line in result.stdout.split("\n"):
        if line:
            yield json.loads(line)


def quota_for_refresh(today):
    """Protect scheduled and event-driven rebuilds. Always allow an explicit rebuild."""
    if (os.getenv("GITHUB_ACTIONS") != "true" or
            os.getenv("GITHUB_EVENT_NAME") not in {"issues", "issue_comment", "schedule"} or
            not TRIAL_START <= today <= END + ONE_DAY or not Path("reports/community/me.md").is_file()):
        return {}
    result = subprocess.check_output(["gh", "api", "rate_limit"], text=True)
    return json.loads(result)["resources"]


def defer_if_busy(resources, api, count, group=100):
    """Estimate the pages still to read, allowing for concurrent changes and pagination."""
    if not resources or not count:
        return False
    needed = (count + group - 1) // group
    remaining = resources[api]["remaining"]
    if remaining >= needed + 4:
        return False
    print(f"::notice::Low {api} API quota. Keeping published reports until the next refresh.")
    return True


def main():
    from reports import publish
    from community import interact
    from reactions import BATCH_SIZE, read_reactions

    repo = os.environ["GITHUB_REPOSITORY"]
    root = "https://github.com/" + repo
    today = datetime.now(ZONE).date()
    issues = list(fetch(repo, "?state=all&sort=created&direction=asc&per_page=100"))
    quota = quota_for_refresh(today)
    if defer_if_busy(quota, "core", max(1, sum(i.get("comments") or 0 for i in issues))):
        return
    comments = list(fetch(repo, "/comments?per_page=100&sort=created&direction=asc"))
    official, trial = collect(issues, comments, root, today)
    nodes = sum(bool(n.node) for m in official.learners.values() for n in m.notes)
    if defer_if_busy(quota, "graphql", nodes, BATCH_SIZE):
        return
    # A failed read must never be interpreted as everyone removing their reactions.
    social = interact(official, comments, read_reactions(official), root, today)
    publish(Path("."), root, today, official, trial, social, issues)


if __name__ == "__main__":
    main()
