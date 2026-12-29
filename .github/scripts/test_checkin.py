import csv
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from batch import should_build
from checkin import (END, FIRST_FIELD, ONE_DAY, START, TRIAL_START, ZONE,
                     collect, parse, streaks)
from reports import export, find_mine, publish

ROOT = "https://github.com/example/pqc"
AUTHOR = {"login": "reader", "id": 7, "type": "User"}
FIRST = "2027-01-09T16:00:00Z"


def issue(number=2, body="", title="【学习档案】我的记录", user=AUTHOR, when=FIRST, **extra):
    return dict(number=number, user=user, title=title, body=body, created_at=when, **extra)


def comment(cid=10, body="打卡", when=FIRST, user=AUTHOR, number=2, **extra):
    return dict(id=cid, body=body, user=user, created_at=when,
                issue_url=f"https://api.github.com/repos/example/pqc/issues/{number}", **extra)


def data(items, journals=None, today=END):
    return collect([issue()] if journals is None else journals, items, ROOT, today)


class Rules(unittest.TestCase):
    def test_legacy_and_current_markers(self):
        for message in ("打卡", "#打卡", " # 打卡\r\n ", "✅", "打卡：", "打卡 "):
            with self.subTest(message=message):
                self.assertEqual(parse(message), "")
        for message in ("打卡 记了一点", "打卡：有收获", "# 打卡\r\n补充", "✅\n问题"):
            self.assertEqual(parse(message), "学习笔记")
        self.assertEqual(parse("打卡\nhttps://example.org"), "附链接的笔记")
        self.assertEqual(parse("打卡\n![图](https://example.org)"), "图片笔记")

    def test_title_requires_explicit_consent_and_plain_text(self):
        self.assertEqual(parse("打卡｜我的第一篇 PQC 笔记？\n内容不会写入索引"), "我的第一篇 PQC 笔记？")
        self.assertEqual(parse("打卡 | Another title"), "Another title")
        self.assertEqual(parse("打卡\n普通笔记"), "学习笔记")
        for title in ["x | y", "@someone", "[A](https://example.org)", "<img>", "x" * 37]:
            self.assertEqual(parse("打卡｜" + title), "学习笔记")

    def test_conversation_is_not_a_checkin(self):
        for text in ("打卡了吗", "打卡失败", "打卡机", "收到", "> 打卡", "", None,
                     "我也来\n打卡", "## 讨论", "### 首次打卡\n\n打卡"):
            self.assertIsNone(parse(text))

    def test_only_new_form_counts_on_day_one(self):
        old = issue(body="旧档案\n#打卡\n我的笔记")
        self.assertFalse(data([], [old])[0].learners[7].days)
        for text in ("打卡", "打卡\n我的笔记", "直接在表单写下笔记"):
            first = issue(body=FIRST_FIELD + "\r\n\r\n" + text)
            person = data([], [first])[0].learners[7]
            self.assertEqual(list(person.days), [START])
            self.assertEqual(person.days[START].url, ROOT + "/issues/2")
            self.assertEqual(len(person.notes), int(text != "打卡"))
        early = issue(body=FIRST_FIELD + "\n\n打卡", when="2027-01-09T15:59:59Z")
        self.assertFalse(data([], [early])[0].learners[7].days)

    def test_trial_and_official_are_isolated(self):
        journals = [issue(), issue(5, title="【测试档案】试用")]
        items = [comment(1, when="2027-01-09T15:59:59Z"), comment(2),
                 comment(3, when="2027-01-09T15:59:59Z", number=5), comment(4, number=5)]
        main, trial = data(items, journals)
        self.assertEqual(len(main.dates), 60)
        self.assertEqual(len(trial.dates), 14)
        self.assertEqual(list(main.learners[7].days), [START])
        self.assertEqual(list(trial.learners[7].days), [START - ONE_DAY])

    def test_shanghai_boundaries_edit_timestamp_and_future(self):
        items = [comment(1, when="2027-01-09T15:59:59Z"), comment(2, updated_at="2027-02-02T00:00:00Z"),
                 comment(3, when="2027-03-10T15:59:59Z"), comment(4, when="2027-03-10T16:00:00Z")]
        self.assertEqual(list(data(items)[0].learners[7].days), [START, END])
        self.assertEqual(list(data(items, today=START)[0].learners[7].days), [START])

    def test_identity_not_login_bot_pr_or_other_people(self):
        other = dict(AUTHOR, id=8)
        bot = dict(AUTHOR, type="Bot")
        journals = [issue(), issue(3, user=bot), issue(4, user=other, pull_request={}),
                    issue(5, title="【提问】怎么开始"), issue(6, user=None), issue(7, user=dict(AUTHOR, login="|bad|"))]
        items = [comment(1, user=other), comment(2, user=bot), comment(3, user=None),
                 comment(4, number=4, user=other), comment(5, number=5)]
        people = data(items, journals)[0].learners
        self.assertEqual(list(people), [7])
        self.assertFalse(people[7].days)

    def test_merge_journals_and_dedupe_pages(self):
        items = [comment(13, number=9), comment(12, "打卡\n一"), comment(12, "打卡\n一"),
                 comment(11, "# 打卡\n二", number=9)]
        person = data(items, [issue(9), issue()])[0].learners[7]
        self.assertEqual(person.number, 2)
        self.assertEqual(len(person.days), 1)
        self.assertEqual(person.days[START].comment, 13)
        self.assertEqual([n.comment for n in person.notes], [12, 11])
        # A lighter check-in later in the day never hides the earlier note.
        later = comment(14, when="2027-01-10T02:00:00Z")
        self.assertEqual(data([later, comment(16)])[0].learners[7].days[START].comment, 14)

    def test_streaks(self):
        days = [START + ONE_DAY * n for n in (0, 1, 2, 5, 6)]
        self.assertEqual(streaks(days, START + ONE_DAY * 7, END), (2, 3))
        self.assertEqual(streaks(days, START + ONE_DAY * 8, END), (0, 3))
        self.assertEqual(streaks([], START, END), (0, 0))
        self.assertEqual(streaks([END], END + ONE_DAY * 10, END), (1, 1))
        self.assertEqual(streaks([END - ONE_DAY], END + ONE_DAY, END), (0, 1))

    def test_csv_preserves_columns_bom_and_blanks(self):
        official, trial = data([comment()], today=START + ONE_DAY * 2)
        text = export(official, START + ONE_DAY * 2)
        self.assertTrue(text.startswith("\ufeffGitHub,"))
        rows = list(csv.reader(StringIO(text)))
        self.assertEqual(len(rows[0]), 62)
        self.assertEqual(rows[1][:5], ["reader", "1", "0", "", ""])
        self.assertEqual(rows[1][-1], "1")
        self.assertEqual(len(export(trial, START).splitlines()), 1)

    def test_lookup_is_personal_and_specific(self):
        self.assertIn("author%3A%40me", find_mine(ROOT))
        self.assertIn("in%3Atitle", find_mine(ROOT))
        self.assertNotEqual(find_mine(ROOT), find_mine(ROOT, "测试档案"))


class Views(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def build(self, items, journals=None, today=START):
        publish(self.base, ROOT, today, *data(items, journals, today))
        return {f.relative_to(self.base).as_posix(): f.read_text(encoding="utf-8")
                for f in self.base.rglob("*") if f.is_file()}

    def test_checkin_note_edit_delete_and_cleanup(self):
        plain = self.build([comment()])
        self.assertIn("#issuecomment-10", plain["reports/people/7.md"])
        self.assertNotIn("#issuecomment-10", plain["NOTES.md"])
        item = comment(10, "打卡\n敏感文本 @user | <img onerror=bad> /秘密")
        full = self.build([item])
        self.assertIn("#issuecomment-10", full["NOTES.md"])
        self.assertIn("reports/notes/2027-01-10.md", full)
        self.assertNotIn("敏感文本", "".join(full.values()))
        self.assertEqual(full, self.build([item]))
        self.assertEqual(plain, self.build([comment()]))
        gone = self.build([])
        self.assertNotIn("#issuecomment-10", "".join(gone.values()))
        extra = self.base / "reports/people/manual.md"
        extra.write_text("handwritten", encoding="utf-8")
        removed = self.build([], [])
        self.assertNotIn("reports/people/7.md", removed)
        self.assertIn("reports/people/manual.md", removed)

    def test_title_shows_in_profile_and_square_without_body(self):
        out = self.build([comment(body="打卡｜一个公开标题\n这段不复制")])
        for name in ("NOTES.md", "reports/notes/2027-01-10.md", "reports/people/7.md"):
            self.assertIn("[一个公开标题](", out[name])
        self.assertNotIn("这段不复制", str(out))

    def test_trial_stays_out_of_gallery(self):
        journal = issue(5, title="【测试档案】练习")
        result = self.build([comment(body="打卡\n测试", number=5, when="2026-12-27T12:10:00Z")],
                            [journal], today=TRIAL_START)
        self.assertIn("#issuecomment-10", result["TEST-CHECKIN.md"])
        self.assertNotIn("reports/people/7.md", result)
        self.assertNotIn("#issuecomment-10", result["NOTES.md"])

    def test_archive_daily_links_and_cutoff(self):
        items = [comment(100 + k, "打卡\n笔记", (datetime.fromisoformat(FIRST.replace("Z", "+00:00")) +
                                   k * ONE_DAY).isoformat()) for k in range(60)]
        output = self.build(items, today=END + ONE_DAY)
        self.assertEqual(output["NOTES.md"].count("#issuecomment-"), 20)
        self.assertEqual(len([k for k in output if k.startswith("reports/notes/")]), 60)
        self.assertIn("60 天", output["reports/people/7.md"])
        self.assertIn("03/10", output["reports/weeks/09.md"])
        self.assertNotIn("03/11", output["reports/weeks/09.md"])
        self.assertIn("已结束", output["CHECKIN.md"])
        for name, content in output.items():
            for link in re.findall(r"\]\(([^)]+)\)", content):
                if link.startswith("https://"):
                    self.assertTrue(link == ROOT or link.startswith(ROOT + "/") or
                                    link == "https://raw.githubusercontent.com/example/pqc/main/reports/cards/7.svg", link)
                else:
                    target = ((self.base / name).parent / link).resolve()
                    self.assertTrue(target.is_file() or target in {
                        (self.base / "README.md").resolve(), (self.base / "COMMUNITY.md").resolve()
                    }, (name, link))

    def test_multiple_users_independent(self):
        b = dict(AUTHOR, login="anna", id=42)
        result = self.build([comment(11), comment(12, user=b, number=3)], [issue(), issue(3, user=b)])
        self.assertIn("**2** 人次", result["CHECKIN.md"])
        self.assertIn("#issuecomment-12", result["reports/people/42.md"])
        self.assertNotIn("#issuecomment-11", result["reports/people/42.md"])

    def test_batch_gate(self):
        current = datetime(2027, 1, 11, 10, tzinfo=ZONE)
        recent = current - timedelta(minutes=5)
        bot = "github-actions[bot]"
        self.assertFalse(should_build("issue_comment", current, recent, bot))
        self.assertTrue(should_build("schedule", current, current - timedelta(minutes=15), bot))
        self.assertTrue(should_build("workflow_dispatch", current, recent, bot))
        self.assertTrue(should_build("push", current, recent, bot))
        self.assertTrue(should_build("issue_comment", current, recent, "maintainer"))
        self.assertFalse(should_build("schedule", current + ONE_DAY * 365, current, bot))
        self.assertTrue(should_build("issue_comment", current + ONE_DAY * 365, current, bot))
        midnight = current.replace(hour=0)
        self.assertTrue(should_build("issue_comment", midnight, midnight - timedelta(minutes=1), bot))


if __name__ == "__main__":
    unittest.main()
