"""Build public community statistics from the same formal journals as attendance."""
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
import re

from checkin import ONE_DAY, TITLE_TEXT, ZONE

EMOJI = {"THUMBS_UP": "👍", "HEART": "❤️", "HOORAY": "🎉", "ROCKET": "🚀",
         "EYES": "👀", "CONFUSED": "😕", "LAUGH": "😄", "THUMBS_DOWN": "👎"}
POSITIVE = {"THUMBS_UP", "HEART", "HOORAY", "ROCKET"}
OPT_IN = "开启公开收藏"
OPT_OUT = "关闭公开收藏"
THANKS = re.compile(r"感谢[ \t]+@([a-zA-Z0-9][a-zA-Z0-9_-]*)")


def shanghai(when):
    return datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(ZONE)


@dataclass
class Participation:
    peers: set = field(default_factory=set)
    outgoing: set = field(default_factory=set)
    incoming: set = field(default_factory=set)
    active_days: set = field(default_factory=set)
    messages: int = 0
    replies: int = 0
    sent: int = 0
    received: int = 0
    first_response: bool = False
    recognized: bool = False
    recommended: bool = False
    shelf: list = field(default_factory=list)
    public_since: object = None
    thanked: list = field(default_factory=list)


@dataclass
class Feedback:
    note: object
    author: int
    emoji: Counter = field(default_factory=Counter)
    readers: set = field(default_factory=set)
    first: tuple = ()
    linked: int = 0

    def respond(self, uid, posted, kind=None):
        self.readers.add(uid)
        if not self.first or (posted, uid) < self.first:
            self.first = (posted, uid)
        if kind:
            self.emoji[kind] += 1
        else:
            self.linked += 1

    def summary(self):
        signals = [f"{symbol} {self.emoji[key]}" for key, symbol in EMOJI.items() if self.emoji[key]]
        if self.linked:
            signals.append(f"💬 {self.linked}")
        return "　".join(signals) or "—"


@dataclass
class Community:
    stats: dict
    notes: dict
    thanks: list = field(default_factory=list)

    def newest(self):
        return sorted(self.notes.values(), key=lambda x: (x.note.time, x.note.comment, x.author), reverse=True)


def interact(period, comments, reactions, root, today):
    """An interaction never modifies the attendance records or creates a journal."""
    members = period.learners
    stats = {uid: Participation() for uid in members}
    notes = {n.url: Feedback(n, uid) for uid, person in members.items() for n in person.notes}
    social = Community(stats, notes)
    names = {m.login.casefold(): uid for uid, m in members.items()}
    # A journal is a flat thread. Only a permalink in the same thread can attribute a reply.
    link = re.compile(re.escape(root) + r"/issues/[0-9]+(?:#issuecomment-[0-9]+)?(?![\w/#-])",
                      re.IGNORECASE)
    switches = {}
    seen = set()
    cutoff = min(today, period.end)

    def connect(sender, recipient, when):
        stats[sender].peers.add(recipient)
        stats[recipient].peers.add(sender)
        stats[sender].outgoing.add(recipient)
        stats[recipient].incoming.add(sender)
        stats[sender].active_days.add(when.date())

    for row in comments:
        number = int(row["issue_url"].rstrip("/").rsplit("/", 1)[-1])
        owner = period.journals.get(number)
        user = row.get("user") or {}
        uid, cid = user.get("id"), int(row["id"])
        if not owner or uid not in members or user.get("type") != "User" or cid in seen:
            continue
        seen.add(cid)
        body = (row.get("body") or "").strip()
        if not body:
            continue
        created = shanghai(row["created_at"])
        if uid == owner and body in {OPT_IN, OPT_OUT}:
            # Respect a later withdrawal even after graduation. Never backfill earlier hearts.
            changed = shanghai(row.get("updated_at") or row["created_at"])
            if changed.date() <= today:
                switches[uid] = max(switches.get(uid, ()), (changed, cid, body))
            continue
        if not period.start <= created.date() <= cutoff:
            continue
        thread = f"{root}/issues/{number}"
        if uid == owner:
            # Only publish explicit thanks, and never copy the free-form message.
            match = THANKS.fullmatch(body.splitlines()[0].strip())
            target = names.get(match[1].casefold()) if match else None
            if target and target != uid:
                event = (created, uid, target, f"{thread}#issuecomment-{cid}")
                social.thanks.append(event)
                stats[target].thanked.append(event)
            continue
        connect(uid, owner, created)
        stats[uid].messages += 1
        stats[owner].replies += 1
        for ref in set(link.findall(body)):
            url = root + ref[len(root):]
            target = notes.get(url)
            if target and url.split("#", 1)[0] == thread and created >= target.note.time:
                target.respond(uid, created)

    for uid, (when, _, command) in switches.items():
        if command == OPT_IN:
            stats[uid].public_since = when
    seen_signals = set()
    for url, uid, kind, iso in reactions:
        target = notes.get(url)
        if not target or uid not in members or uid == target.author or kind not in EMOJI:
            continue
        created = shanghai(iso)
        key = (url, uid, kind)
        if created < target.note.time or created.date() > cutoff or key in seen_signals:
            continue
        seen_signals.add(key)
        connect(uid, target.author, created)
        target.respond(uid, created, kind)
        sender, receiver = stats[uid], stats[target.author]
        sender.sent += 1
        receiver.received += 1
        if kind in POSITIVE:
            receiver.recognized = True
        if kind == "ROCKET":
            receiver.recommended = True
        if kind == "HEART" and sender.public_since and created >= sender.public_since:
            sender.shelf.append((created, url))

    for target in notes.values():
        if target.first:
            stats[target.first[1]].first_response = True
    for item in stats.values():
        item.shelf.sort(reverse=True)
        item.thanked.sort(reverse=True)
    social.thanks.sort(reverse=True)
    return social


def wish_groups(issues):
    """Classify public suggestions using maintainer labels. Keep the proposal text in its Issue."""
    groups = {label: [] for label in ("收集中", "考虑中", "已安排", "已实现", "已关闭")}
    for item in issues:
        title = (item.get("title") or "").strip()
        if ("pull_request" in item or not title.startswith("【心愿】") or
                (item.get("user") or {}).get("type") != "User"):
            continue
        labels = set(item.get("labels") or [])
        if "已实现" in labels:
            group = "已实现"
        elif item.get("state") == "closed":
            group = "已关闭"
        elif "已安排" in labels:
            group = "已安排"
        elif "考虑中" in labels:
            group = "考虑中"
        else:
            group = "收集中"
        public = title[len("【心愿】"):].strip()
        groups[group].append((int(item["number"]), public if TITLE_TEXT.fullmatch(public) else "查看提议"))
    return groups


def reflection(person, end):
    return next((n for n in person.notes if n.day >= end - 6 * ONE_DAY and n.kind == "结营回顾"), None)


def badges(person, stats, end):
    count = len(person.days)
    conditions = [
        (count, "🌱 初次相遇"), (person.notes, "📝 第一次分享"),
        (count >= 7, "🔥 七日同行"), (count >= 15, "🌙 半月相伴"),
        (count >= 30, "🌳 一月同行"), (stats.messages, "💬 打破沉默"),
        (len(stats.peers) >= 5, "🤝 社区连接"), (stats.recognized, "❤️ 收到认可"),
        (stats.recommended, "🚀 社区推荐"), (stats.first_response, "✨ 温暖回应"),
        (reflection(person, end), "📸 共学留影"), (count, "🌍 Genesis Pioneer"),
    ]
    return [badge for valid, badge in conditions if valid]


def waiting(period, social):
    # Keep one unanswered note per learner so prolific writers cannot crowd out others.
    by_person = {}
    for item in social.newest():
        if not item.readers:
            by_person.setdefault(item.author, item)
    return sorted(by_person.values(), key=lambda x: (len(period.learners[x.author].notes) != 1,
                                                    x.note.time, x.author))


def suggestions(period, social, today):
    """Stable daily rotation. Offer scarce categories first, never repeat a learner."""
    day = min(today, period.end)
    offset = max(0, (day - period.start).days)
    notes = social.newest()
    recent = day - 6 * ONE_DAY
    groups = [
        ("初次见面", [n for n in notes if min(period.learners[n.author].days) == day]),
        ("本周推荐", [n for n in notes if n.emoji["ROCKET"] and n.note.day >= recent]),
        ("等待回应", waiting(period, social)),
        ("今天发布", [n for n in notes if n.note.day == day]),
        ("翻翻旧帖", [n for n in notes if n.note.day < recent]),
        ("随便读读", notes),
    ]
    result, used = [], set()
    for title, group in groups:
        unique = {}
        for item in group:
            if item.author not in used:
                unique.setdefault(item.author, item)
        if unique:
            item = list(unique.values())[offset % len(unique)]
            result.append((title, item))
            used.add(item.author)
        if len(result) == 5:
            break
    return result
