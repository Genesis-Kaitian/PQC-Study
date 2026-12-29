from datetime import datetime, timedelta
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import unquote
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from activity import fold, icalendar, schedule
from card import COLORS
from checkin import END, FIRST_FIELD, ONE_DAY, START, collect, defer_if_busy
from community import badges, interact, OPT_IN, OPT_OUT, reflection, suggestions, waiting, wish_groups
from reactions import BATCH_SIZE, read_reactions
from reports import publish
from test_checkin import AUTHOR, FIRST, ROOT, comment, issue

B = dict(AUTHOR, id=8, login="sam")
C = dict(AUTHOR, id=9, login="jo")
D = dict(AUTHOR, id=10, login="outside")
JOURNALS = [issue(), issue(3, user=B), issue(4, user=C)]
NOTE = comment(1, "打卡｜今天的收获\n不应被复制")
LINK = ROOT + "/issues/2#issuecomment-1"


def at(offset=1, day=0):
    first = datetime.fromisoformat(FIRST.replace("Z", "+00:00"))
    return (first + timedelta(seconds=offset, days=day)).isoformat()


def build(rows, events=(), journals=JOURNALS, today=END):
    period, trial = collect(journals, rows, ROOT, today)
    social = interact(period, rows, events, ROOT, today)
    return period, trial, social


def render(d, args, today=END):
    publish(d, ROOT, today, *args)
    return {p.relative_to(d).as_posix(): p.read_text(encoding="utf-8")
            for p in d.rglob("*") if p.is_file()}


class Interactions(unittest.TestCase):
    def test_unique_directions_and_first_note(self):
        rows = [NOTE, comment(2, "谢谢", at(1), B), comment(3, "再见", at(3), B),
                comment(4, "你好", at(4), AUTHOR, 3), comment(5, "打卡\n第二篇", at(5))]
        args = build(rows, [(LINK, 9, "HEART", at(2))])
        data = args[-1].stats[7]
        self.assertEqual(data.incoming, {8, 9})
        self.assertEqual(data.outgoing, {8})
        self.assertEqual(data.peers, {8, 9})
        with TemporaryDirectory() as tmp:
            files = render(Path(tmp), args, END + ONE_DAY)
            summary = files["reports/community/yearbook.md"]
            self.assertIn("共 **2 对**，其中 **1 对**互相回应过", summary)
            self.assertIn("**1 位**的第一篇笔记收到了回应", summary)
            self.assertIn("本期未达", summary)
            self.assertNotIn("进行中", summary)

    def test_wishlist_progress_and_public_titles(self):
        raw = [
            issue(50, title="【心愿】欢迎交流", body="提案正文不收录"),
            issue(51, title="【心愿】<script>", labels=["考虑中"]),
            issue(52, title="【心愿】期待分享会", labels=["考虑中", "已安排"]),
            issue(53, title="【心愿】提议", labels=["已实现"], state="closed"),
            issue(54, title="【心愿】讨论", labels=["已安排"], state="closed"),
            issue(55, title="【心愿】略过", pull_request={}),
            issue(56, title="【心愿】略过", user=dict(B, type="Bot")),
            issue(57, title="【学习档案】我的心愿"),
        ]
        groups = wish_groups(raw)
        self.assertEqual([g[0][0] for g in groups.values()], list(range(50, 55)))
        self.assertEqual(groups["考虑中"], [(51, "查看提议")])
        with TemporaryDirectory() as tmp:
            publish(Path(tmp), ROOT, END, *build([]), issues=raw)
            board = (Path(tmp) / "reports/community/wishes.md").read_text(encoding="utf-8")
            self.assertIn("[#52　期待分享会]", board)
            self.assertNotIn("提案正文", board)
            self.assertNotIn("略过", board)
            self.assertNotIn("<script>", board)

    def test_self_bot_outside_duplicate_and_late_reactions(self):
        rows = [NOTE, comment(2, "hi", user=D), comment(3, "hi", user=dict(B, type="Bot"))]
        events = [(LINK, 7, "HEART", at()), (LINK, 10, "HEART", at()),
                  (LINK, 8, "ROCKET", at(-1)), (LINK, 8, "ROCKET", at(day=60))]
        p, _, s = build(rows, events)
        self.assertEqual([i.author for i in waiting(p, s)], [7])
        self.assertFalse(s.stats[7].peers)
        self.assertEqual(len(p.learners[7].days), 1)
        self.assertEqual(s.notes[LINK].summary(), "—")
        p, _, s = build(rows, events + [(LINK, 8, "ROCKET", at())] * 2)
        self.assertFalse(waiting(p, s))
        self.assertEqual(s.stats[7].received, 1)
        self.assertEqual(s.notes[LINK].summary(), "🚀 1")
        self.assertEqual(s.stats[8].peers, {7})
        self.assertTrue(s.stats[8].first_response)
        self.assertTrue(s.stats[7].recommended)
        self.assertFalse(p.learners[8].days)

    def test_reply_attribution_exact_thread_only(self):
        other = comment(8, "打卡\n第二篇", at())
        rows = [NOTE, other, comment(10, "我来打卡", at(2), B), comment(11, LINK, at(3), B, 4),
                comment(12, LINK + "9", at(3), B), comment(13, LINK, at(4))]
        p, _, s = build(rows)
        self.assertEqual(s.stats[7].replies, 2)
        self.assertEqual(s.stats[8].messages, 3)
        self.assertFalse(s.notes[LINK].readers)
        self.assertEqual([i.note.comment for i in waiting(p, s)], [8])
        response = comment(20, f"{LINK}\n谢谢分享 {LINK}", at(5), B)
        p, _, s = build(rows + [response, response])
        self.assertEqual(s.notes[LINK].linked, 1)
        self.assertEqual(s.notes[LINK].readers, {8})
        self.assertEqual(s.stats[7].replies, 3)
        self.assertEqual(s.stats[8].messages, 4)
        self.assertFalse(p.learners[8].days)

    def test_first_day_issue_and_comment_links_do_not_collide(self):
        journals = [issue(body=FIRST_FIELD + "\n\n打卡\n第一篇"), JOURNALS[1]]
        rows = [NOTE, comment(14, LINK, at(8), B)]
        p, _, s = build(rows, journals=journals)
        self.assertEqual([n.note.url for n in waiting(p, s)], [ROOT + "/issues/2"])
        events = [(ROOT + "/issues/2", 8, "EYES", at())]
        p, _, s = build(rows, events, journals)
        self.assertFalse(waiting(p, s))
        self.assertFalse(s.stats[7].recognized)

    def test_shelf_consent_and_withdrawal(self):
        on = comment(2, OPT_IN, at(2), B, 3)
        off = comment(4, OPT_OUT, at(4), B, 3)
        early = [(LINK, 8, "HEART", at())]
        heart = [(LINK, 8, "HEART", at(3))]
        for rows, events in (([NOTE], heart), ([NOTE, on], early), ([NOTE, on, off], heart),
                             ([NOTE, on], []), ([NOTE, on, off, comment(5, OPT_IN, at(5), B, 3)], heart),
                             ([NOTE, dict(on, updated_at=at(6))], heart),
                             ([NOTE, dict(on, issue_url=NOTE["issue_url"])], heart)):
            p, _, s = build(rows, events)
            self.assertFalse(s.stats[8].shelf)
            self.assertFalse(p.learners[8].days)
        p, _, s = build([NOTE, on], heart)
        self.assertEqual([url for _, url in s.stats[8].shelf], [LINK])
        self.assertFalse(p.learners[8].days)
        _, _, s = build([NOTE, on, dict(off, created_at=at(day=61))], heart, today=END + 2 * ONE_DAY)
        self.assertIsNone(s.stats[8].public_since)

    def test_thanks_are_opt_in_in_own_journal_and_do_not_credit(self):
        rows = [comment(2, "感谢 @Sam\n谢谢这位同学"), comment(3, "感谢 @sam", user=B),
                comment(4, "感谢 @reader"), comment(5, "感谢 @outside"),
                comment(6, "感谢 @sam 这种也不会被当成命令"), comment(7, "> 感谢 @sam")]
        p, _, s = build(rows)
        self.assertEqual(len(s.thanks), 1)
        self.assertEqual(s.thanks, s.stats[8].thanked)
        self.assertFalse(p.learners[7].days)
        self.assertFalse(s.stats[7].peers - {8})
        self.assertIn("issuecomment-2", s.thanks[0][-1])

    def test_discovery_distinct_authors_and_stable_rotation(self):
        users = [dict(AUTHOR, login=f"p{i}", id=20+i) for i in range(12)]
        journals = [issue(i+2, user=u) for i, u in enumerate(users)]
        rows = [comment(i*2 + j, "打卡\n收获", at(i + j), user, i+2)
                for i, user in enumerate(users) for j in (1, 2)]
        p, _, s = build(rows, [], journals)
        picks = suggestions(p, s, START)
        self.assertEqual(picks, suggestions(p, s, START))
        self.assertEqual(len(picks), len({i.author for _, i in picks}))
        self.assertNotEqual(suggestions(p, s, START+ONE_DAY), suggestions(p, s, START+2*ONE_DAY))
        self.assertEqual(len(waiting(p, s)), len(users))
        self.assertEqual(suggestions(p, s, END), suggestions(p, s, END + ONE_DAY))

    def test_badges_closing_and_first_responder(self):
        entries = [comment(i+11, "打卡", at(day=i)) for i in range(30)]
        rows = entries + [NOTE, comment(45, "打卡｜结营回顾", at(day=52))]
        p, _, s = build(rows, [(LINK, 9, "HEART", at(2)), (LINK, 8, "ROCKET", at(1))])
        self.assertFalse(reflection(p.learners[7], END))
        self.assertTrue(s.stats[8].first_response)
        self.assertFalse(s.stats[9].first_response)
        awards = badges(p.learners[7], s.stats[7], END)
        for award in ["🌍 Genesis Pioneer", "🌳 一月同行", "🚀 社区推荐", "❤️ 收到认可"]:
            self.assertIn(award, awards)
        p, _, s = build(rows + [comment(46, "打卡｜结营回顾", at(day=53))])
        self.assertIn("📸 共学留影", badges(p.learners[7], s.stats[7], END))

    def test_shelf_removed_after_unheart_close_and_deletion(self):
        rows = [NOTE, comment(8, OPT_IN, at(), B, 3)]
        hearts = [(LINK, 8, "HEART", at(2))]
        path = "reports/favorites/8.md"
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            api = render(d, build(rows, hearts))
            self.assertIn(LINK, api[path])
            self.assertNotIn("不应被复制", str(api))
            withdrawn = render(d, build(rows))
            self.assertNotIn(LINK, withdrawn[path])
            self.assertIn(LINK, withdrawn["reports/community/waiting.md"])
            closed = render(d, build(rows + [comment(10, OPT_OUT, at(3), B, 3)], hearts))
            self.assertNotIn(path, closed)
            self.assertNotIn("favorites/8.md", closed["reports/people/8.md"])
            removed = render(d, build(rows[1:], hearts, JOURNALS[1:]))
            self.assertNotIn(LINK, str(removed))
            for name in ["people/7.md", "cards/7.svg", "recaps/7.md"]:
                self.assertNotIn(f"reports/{name}", removed)

    def test_reports_cards_and_nav(self):
        rows = [NOTE, comment(2, "感谢 @sam\n私有测试字符串"), comment(3, "打卡", at(day=1)),
                comment(4, "hello", at(4), AUTHOR, 3), comment(5, "打卡｜结营回顾\n好", at(day=59))]
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            active = render(d, build(rows))
            args = build(rows, [(LINK, 8, "HEART", at(3))], today=END + ONE_DAY)
            finished = render(d, args, END + ONE_DAY)
            self.assertIn("阶段回顾", active["reports/recaps/7.md"])
            self.assertIn("结营报告", finished["reports/recaps/7.md"])
            self.assertIn("留给自己的话", finished["reports/recaps/7.md"])
            self.assertIn("3 天", finished["reports/people/7.md"])
            self.assertIn("issuecomment-2", finished["reports/people/8.md"])
            self.assertNotIn("私有测试字符串", str(finished))
            self.assertEqual(finished, render(d, args, END + ONE_DAY))
            svg = ET.fromstring(finished["reports/cards/7.svg"])
            boxes = [n for n in svg.iter() if n.tag.endswith("rect") and len(n)]
            self.assertEqual(len(boxes), 60)
            self.assertEqual(boxes[0].get("fill"), COLORS[3])
            self.assertEqual(boxes[1].get("fill"), COLORS[1])
            self.assertEqual(boxes[59].get("fill"), COLORS[2])
            self.assertIn("2027-03-10", boxes[59][0].text)
            self.assertNotIn("script", [n.tag.split("}")[-1] for n in svg.iter()])
            hub = unquote(finished["reports/community/me.md"])
            for query in ["author:@me", "commenter:@me", "mentions:@me", "-author:@me", "sort:updated-desc"]:
                self.assertIn(query, hub)

    def test_no_trial_or_prestart_leaks(self):
        journals = [issue(3, user=B), issue(8, title="【测试档案】")]
        rows = [comment(4, OPT_IN, at(-10), B, 3), comment(5, "打卡｜练习", at(-5), AUTHOR, 8),
                comment(6, "hello", at(-4), B, 8), comment(7, OPT_IN, at(-2), AUTHOR, 8)]
        p, _, s = build(rows, journals=journals, today=START-ONE_DAY)
        self.assertFalse(s.notes)
        self.assertEqual(set(s.stats), {8})
        self.assertIsNotNone(s.stats[8].public_since)
        self.assertFalse(s.stats[8].peers)
        self.assertFalse(suggestions(p, s, END))


class ReactionAPI(unittest.TestCase):
    @patch("builtins.print")
    def test_insufficient_quota_defers_automatic_refresh(self, log):
        resources = {"core": {"remaining": 124}, "graphql": {"remaining": 5}}
        self.assertFalse(defer_if_busy({}, "core", 99000))
        self.assertFalse(defer_if_busy(resources, "core", 12000))
        self.assertTrue(defer_if_busy(resources, "core", 12001))
        self.assertFalse(defer_if_busy(resources, "graphql", 100))
        self.assertTrue(defer_if_busy(resources, "graphql", 101))
        self.assertEqual(log.call_count, 2)

    def test_missing_reaction_identity_stops_the_refresh(self):
        with self.assertRaises(RuntimeError):
            build([dict(NOTE, reactions={"total_count": 1})])

    def test_batch_skips_zero_responses_and_paginates(self):
        calls = []
        journals = [issue(body=FIRST_FIELD+"\n\n打卡\n第一篇", node_id="issue", reactions={"total_count": 1})]
        rows = [comment(i, "打卡\n笔记", node_id=f"note-{i}", reactions={"total_count": 1})
                for i in range(1, BATCH_SIZE+1)]
        rows.extend([comment(302, "打卡", node_id="plain", reactions={"total_count": 1}),
                     comment(305, "打卡\n笔记", node_id="ignored", reactions={"total_count": 0})])
        p, _, _ = build(rows, journals=journals)

        def fetch(ids, cursor):
            calls.append((ids, cursor))
            result = []
            for node in reversed(ids):
                more = node == "issue" and not cursor
                entries = [{"content": "HEART", "createdAt": at(5), "user": {"databaseId": 9}},
                           {"content": "EYES", "createdAt": at(5), "user": None}]
                result.append({"id": node, "reactions": {"nodes": entries, "pageInfo": {
                    "endCursor": "page-2" if more else None, "hasNextPage": more}}})
            return {"data": {"nodes": result}}

        actual = list(read_reactions(p, fetch))
        self.assertEqual(len(actual), BATCH_SIZE+2)
        self.assertEqual(len(calls), 3)
        self.assertIn((["issue"], "page-2"), calls)
        self.assertLessEqual(max(len(ids) for ids, _ in calls), BATCH_SIZE)
        self.assertEqual(sum(row[0] == ROOT + "/issues/2" for row in actual), 2)

    def test_partial_api_failure_is_not_a_silent_reset(self):
        p, _, _ = build([dict(NOTE, node_id="x")])
        bad = {"id": "x", "reactions": {"nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": "stuck"}}}
        for resp in [{"errors": [{}]}, {"data": {"nodes": [None]}}, {"data": {"nodes": [bad]}}]:
            with self.assertRaises(RuntimeError):
                list(read_reactions(p, lambda *_: resp))


class Calendar(unittest.TestCase):
    example = dict(id="mock-1", title="共学交流会", start="2027-01-11T20:00:00+08:00",
                   end="2027-01-11T21:00:00+08:00", updated="2027-01-05T01:00:00Z",
                   revision=2, url=ROOT + "/issues/9", cancelled=True)

    def test_boundary_and_time_conversion(self):
        p, trial, _ = build([])
        events = schedule(ROOT, p, trial, [self.example])
        ics = icalendar(events)
        self.assertIn("DTSTART:20270111T120000Z", ics)
        self.assertIn("DTEND:20270111T130000Z", ics)
        self.assertIn("DTSTART;VALUE=DATE:20270310", ics)
        self.assertIn("DTEND;VALUE=DATE:20270311", ics)
        self.assertIn("STATUS:CANCELLED", ics)
        self.assertEqual(ics.count("BEGIN:VEVENT"), 4)
        self.assertEqual(len(set(re.findall(r"UID:(.+)", ics))), 4)
        self.assertNotIn("\n", ics.replace("\r\n", ""))
        line = "SUMMARY:" + "欢迎大家一起 分享" * 17
        self.assertEqual(fold(line).replace("\r\n ", ""), line)
        self.assertTrue(all(len(part.encode()) <= 75 for part in fold(line).split("\r\n")))

    def test_invalid_calendar_fails_before_writing(self):
        p, trial, _ = build([])
        for change in [dict(id="end"), dict(title="恶意\r\nBEGIN:BAD"),
                       dict(url="javascript:alert(1)"), dict(end=self.example["start"]),
                       dict(start="2027-01-10T20:00:00")]:
            with self.assertRaises(ValueError):
                schedule(ROOT, p, trial, [dict(self.example, **change)])


if __name__ == "__main__":
    unittest.main()
