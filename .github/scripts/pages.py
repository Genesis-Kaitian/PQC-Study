"""Participant profiles, recaps and discovery pages, all viewable on github.com."""
from collections import defaultdict
from urllib.parse import quote

from card import render_card
from checkin import ONE_DAY, streaks
from community import badges, reflection, suggestions, waiting, wish_groups
from reports import PEOPLE, STAMP, document, find_mine, header, row


NAV = ("[共学首页](../../README.md)　·　[我的共学](me.md)　·　[笔记广场](../../NOTES.md)　·　"
       "[学员目录](../people/README.md)　·　[共学成果](yearbook.md)")


def profile(period, uid):
    return f"[{period.learners[uid].login}](../people/{uid}.md)"


def origin(note):
    return f"[{note.kind}]({note.url})"


def award_list(awards):
    return "　".join(awards) if awards else "参加后，共学纪念徽章会出现在这里。"


def thank_lines(events, period):
    return [f"- {when:%m/%d}　{profile(period, sender)} 感谢 {profile(period, recipient)}　[看原话]({url})"
            for when, sender, recipient, url in events]


def raw_link(root, path):
    return root.replace("https://github.com/", "https://raw.githubusercontent.com/") + "/main/" + path


def recap(person, uid, period, today, social, awards, root):
    stats = social.stats[uid]
    end = period.end
    _, best = streaks(person.days, today, end)
    title = "结营报告" if today > end else "阶段回顾"
    lines = [f"# {person.login} 的 PQC {title}", "",
             f"[个人主页](../people/{uid}.md)　·　[共学纪念册](../community/yearbook.md)　·　"
             f"[保存这份报告]({root}/blob/main/reports/recaps/{uid}.md?raw=true)", "",
             f"![{person.login} 的学习日历](../cards/{uid}.svg)", ""]
    if today <= end:
        lines.extend([f"这是一份阶段记录。北京时间 {end} 结束后，这里会自动变成结营报告。", ""])
    if person.days:
        first, last = min(person.days), max(person.days)
        lines.extend([f"从 **{first:%m 月 %d 日}** 到 **{last:%m 月 %d 日}**，你留下了 **{len(person.days)} 天**记录，"
                      f"其中最长一次连续 **{best} 天**。你分享了 **{len(person.notes)} 篇**笔记。", "",
                      f"你和 **{len(stats.peers)} 位**学员有过互动，在其他档案里留言 **{stats.messages} 次**。"
                      f"你的档案收到 **{stats.replies} 条**同学留言，笔记收到 **{stats.received} 个**表情。", "",
                      "## 值得再看一眼", "",
                      f"- [第一天的记录]({person.days[first].url})　·　[最后一次打卡]({person.days[last].url})"])
        if person.notes:
            lines.append(f"- 第一篇分享　{origin(person.notes[-1])}")
            top = max(person.notes, key=lambda n: len(social.notes[n.url].readers))
            readers = len(social.notes[top.url].readers)
            if readers:
                lines.append(f"- 获得 {readers} 位同学回应　{origin(top)}")
            closing = reflection(person, end)
            if closing:
                lines.append(f"- 留给自己的话　{origin(closing)}")
            elif today <= end:
                lines.append(f"- 想给未来的自己写几句，可以在 {end - 6 * ONE_DAY} 至 {end} 用 `打卡｜结营回顾` 分享。")
    else:
        lines.append("本期没有正式打卡记录。")
    lines.extend(["", "## 共学纪念", "", award_list(awards), ""])
    if today >= period.start:
        lines.extend(["## 每周回看", "", *header(["周次", "日期", "天数", "笔记"])])
    days = period.dates
    for i in range(0, len(days), 7):
        week = days[i:i + 7]
        if week[0] > today:
            break
        lines.append(row([f"第 {i // 7 + 1} 周", f"{week[0]:%m/%d} – {week[-1]:%m/%d}",
                          sum(d in person.days for d in week), sum(n.day in week for n in person.notes)]))
    lines.extend(["", "## 带走自己的笔记", "",
                  f"[本地导出工具]({root}/blob/main/tools/export.html)　·　打开文件页，点右上角的下载图标。"
                  f"用浏览器打开下载的 HTML，填入 `{person.login}`，即可把公开打卡原文保存为 Markdown。", "",
                  "下面保留原帖链接。日期按北京时间统计，互动只计算本期正式学员在档案中的公开留言和笔记表情。", ""])
    lines.extend(f"- {n.day}　{origin(n)}" for n in reversed(person.notes))
    return document(lines)


def profiles(files, root, today, period, social):
    index = ["# PQC 共学 · 个人主页", "",
             f"[今天打卡]({find_mine(root)})　·　[我的共学](../community/me.md)　·　"
             "[笔记广场](../../NOTES.md)　·　[随便逛逛](../community/discover.md)", "",
             "按 GitHub 用户名排序。用浏览器「在页面中查找」搜自己的用户名，点名字打开主页。收藏该页即可直接回来。", "",
             *header(["学员", "累计天数", "笔记", "最近打卡", "打卡入口"])]
    for uid in period.members():
        person = period.learners[uid]
        stats = social.stats[uid]
        issue = f"{root}/issues/{person.number}"
        current, best = streaks(person.days, today, period.end)
        index.append(row([f"[{person.login}]({uid}.md)", len(person.days), len(person.notes),
                          max(person.days, default="—"), f"[个人档案]({issue})"]))
        status = "结营时连续" if today > period.end else "当前连续"
        title = "结营报告" if today > period.end else "阶段回顾"
        awards = badges(person, stats, period.end)
        card_path = f"reports/cards/{uid}.svg"
        files[card_path] = render_card(person, period, stats, len(awards)) + STAMP + "\n"
        lines = [f"# {person.login} 的 PQC 学习记录", "",
                 f"[回到个人档案打卡]({issue})　·　[学员目录](README.md)　·　"
                 f"[笔记广场](../../NOTES.md)　·　[随便逛逛](../community/discover.md)　·　"
                 f"[{title}](../recaps/{uid}.md)", "",
                 f"![{person.login} 的 60 天共学名片](../cards/{uid}.svg)", "",
                 *header(["累计学习", status, "最长连续", "学习笔记"]),
                 row([f"{len(person.days)} 天", f"{current} 天", f"{best} 天", f"{len(person.notes)} 篇"]), "",
                 "<details>", "<summary>把名片放到我的 GitHub 个人资料</summary>", "",
                 "复制下方这行，粘贴到自己的个人资料 README。点击名片能回到这个页面，图片随仓库更新，缓存可能稍有延迟。", "",
                 "```markdown",
                 f"[![PQC Study · {person.login}]({raw_link(root, card_path)})]({root}/blob/main/{PEOPLE}/{uid}.md)",
                 "```", "", "这里只展示本项目的学习记录。GitHub 的贡献日历和官方成就独立计算。", "",
                 "</details>", "", "## 我的共学纪念", "", award_list(awards), "",
                 f"与 **{len(stats.peers)} 位**学员互动　·　给其他学员留言 **{stats.messages} 次**　·　"
                 f"收到留言 **{stats.replies} 条**　·　笔记收到表情 **{stats.received} 个**", ""]
        if stats.peers:
            lines.extend([f"我回应过 {len(stats.outgoing)} 位同学，{len(stats.incoming)} 位同学回应过我。"
                          f"其中 {len(stats.outgoing & stats.incoming)} 位和我互相回应过。"
                          "　[查看本期交流情况](../community/yearbook.md)", ""])
        if stats.thanked:
            lines.extend(["[大家的感谢](../community/thanks.md)", "", *thank_lines(stats.thanked, period), ""])
        if stats.public_since:
            lines.extend([f"## [我的公开收藏 · {len(stats.shelf)} 篇](../favorites/{uid}.md)", ""])
            shelf = [f"# {person.login} 的公开收藏", "", f"[个人主页](../people/{uid}.md)　·　"
                     "[笔记广场](../../NOTES.md)　·　[收藏说明](../community/me.md)", "",
                     "按点 ❤️ 的时间倒序排列。取消表情会在下次同步后移除该项。关闭请在自己的档案中单独评论 `关闭公开收藏`。", ""]
            for stamp, url in stats.shelf:
                item = social.notes[url]
                shelf.append(f"- {stamp:%m/%d}　{origin(item.note)}　·　{profile(period, item.author)}")
            if not stats.shelf:
                shelf.append("开启后，给其他学员的正式笔记点 ❤️ 即可收藏。")
            files[f"reports/favorites/{uid}.md"] = document(shelf)
        else:
            lines.extend(["[如何开启公开收藏](../community/me.md)　·　默认关闭，GitHub 的表情仍然公开。", ""])
        lines.extend([f"[导出打卡原文]({root}/blob/main/tools/export.html)　·　"
                      f"先下载 HTML 文件，再用浏览器打开，填入 `{person.login}`。", ""])
        if person.days:
            by_day = defaultdict(list)
            for note in person.notes:
                by_day[note.day].append(origin(note))
            lines.extend(["## 我的时间线", "", *header(["日期", "打卡原文", "当天笔记"])])
            for day in sorted(person.days, reverse=True):
                links = "　".join(by_day[day]) or "—"
                lines.append(row([day, f"[✅]({person.days[day].url})", links]))
        else:
            lines.append("档案已建立。开营后在自己的档案里评论 `打卡`，记录就会出现在这里。"
                         if today < period.start else "本期还没有打卡记录。")
        files[f"{PEOPLE}/{uid}.md"] = document(lines)
        files[f"reports/recaps/{uid}.md"] = recap(person, uid, period, today, social, awards, root)
    files[f"{PEOPLE}/README.md"] = document(index)


def my_hub(root):
    links = [
        ("今天打卡", 'is:issue author:@me in:title "学习档案"', "找到自己的正式档案，点进去评论"),
        ("我参与过的交流", "is:issue commenter:@me -author:@me", "我在别人帖子下留过言"),
        ("有人提到了我", "is:issue mentions:@me", "帖子或留言中提到了我"),
        ("我发起的内容", "is:issue author:@me", "我的档案、提问和建议"),
        ("去看其他学员", 'is:issue -author:@me in:title "学习档案" sort:updated-desc', "最近有更新的其他档案"),
    ]
    lines = ["# 我的共学", "", NAV, "",
             "**[打开个人主页目录](../people/README.md)**，查找自己的 GitHub 用户名，查看名片、收藏、徽章和报告。", "",
             "以下入口使用当前登录的 GitHub 账号，结果按帖子显示。刚建档时，搜索可能慢一点。", "",
             *header(["入口", "可以找到什么"])]
    for text, query, hint in links:
        lines.append(row([f"[{text}]({root}/issues?q={quote(query)})", hint]))
    lines.extend(["", "## 收藏想再看的笔记", "",
                  "1. 在自己的【学习档案】里单独评论 `开启公开收藏`。这一步只做一次，不计打卡。",
                  "2. 在[笔记广场](../../NOTES.md)点开其他学员的原文，给**那条笔记**点 ❤️。若笔记写在建档表单里，给主帖点 ❤️。",
                  "3. 同步后，个人主页会出现「我的公开收藏」。取消 ❤️ 会移除该项，单独评论 `关闭公开收藏` 可撤下整个清单。", "",
                  "表情本身公开。清单只收录最近一次开启后、在正式期内点的 ❤️。关闭或取消后，旧版 Git 历史仍可能保留链接。"
                  "只想自己留存时，请用浏览器书签。", "",
                  "## 想看看谁回复了我", "",
                  "打开个人档案查看留言。关注某个话题可在单个帖子点 Subscribe。只关注发布消息可在仓库 Watch 中选择 Custom → Releases。"
                  "只关心有人提到自己时，可保留 Participating and @mentions。", "",
                  "[回应一篇笔记](waiting.md)　·　[留一句感谢](thanks.md)　·　[活动与建议](events.md)"])
    return document(lines)


def note_table(period, items, categories=False):
    if not items:
        return ["这里暂时没有笔记。[去广场看看](../../NOTES.md)"]
    rows = header(["缘由" if categories else "日期", "作者", "原文", "回应"])
    for label, item in items:
        rows.append(row([label, profile(period, item.author), origin(item.note), item.summary()]))
    return rows


def community_pages(files, root, today, period, social, issues=()):
    def save(name, title, lines):
        files[f"reports/community/{name}.md"] = document([f"# {title}", "", NAV, "", *lines])

    files["reports/community/me.md"] = my_hub(root)
    display_day = min(today, period.end)
    newcomers = sorted(((min(m.days), uid) for uid, m in period.learners.items() if m.days), reverse=True)
    intro = ("以下是结营日的推荐。" if today > period.end else
             "正式期开启后每天轮换。今天还没有笔记时，可以先去学员目录看看。" if today < period.start else
             f"按北京时间 {display_day} 的记录挑选，每位作者最多出现一次。")
    picks_today = suggestions(period, social, display_day)
    if today > period.end:
        picks_today = [("结营日发布" if text == "今天发布" else text, item) for text, item in picks_today]
    save("discover", "随便逛逛", [
        intro, "", *note_table(period, picks_today, True), "",
        "[等待回应](waiting.md)　·　[大家在读](picks.md)　·　[交流和提问](../../COMMUNITY.md)", "",
        "## 最近第一次打卡的同学", "",
        *([f"- {day}　{profile(period, uid)}" for day, uid in newcomers[:12]] or ["等大家的第一条正式记录。"])])
    pending = waiting(period, social)
    save("waiting", "等待你的回应", [
        "每人展示最近一篇还没有收到其他正式学员表情或原文链接回复的笔记。优先展示首次分享的作者。", "",
        "点开原文，给它一个表情就能回应。想写几句，可以复制笔记旁边「… → Copy link」的链接，贴在**同一档案**的留言里。"
        "普通留言只计交流，系统不会猜它对应哪篇笔记。", "",
        *note_table(period, [(item.note.day, item) for item in pending])])
    picks = ["点 🚀 推荐给大家，👀 表示感兴趣，😕 表示你也有疑问。每栏按发表时间倒序列出最多 10 篇。", ""]
    newest = social.newest()
    for key, title in (("ROCKET", "🚀 社区推荐"), ("EYES", "👀 大家感兴趣"), ("CONFUSED", "😕 一起想想")):
        selected = [(item.note.day, item) for item in newest if item.emoji[key]][:10]
        picks.extend([f"## {title}", "", *note_table(period, selected), ""])
    save("picks", "大家在读", picks)
    save("thanks", "社区感谢墙", [
        "在自己的正式档案中单独发一条评论。首行写 `感谢 @对方的GitHub用户名`，另起一行写原因。"
        "对方也需要有正式档案，GitHub 可能通知对方。这里和对方主页只收录原话链接。", "",
        *(thank_lines(social.thanks, period) or ["还没有公开感谢。"])])
    wishes = wish_groups(issues)
    wish_lines = [f"[提出心愿]({root}/issues/new?template=wish.yml)　·　[活动中心](events.md)　·　"
                  "[其他交流](../../COMMUNITY.md)", "",
                  "点开原帖，给期待的提议点 👍 或补充想法。维护者通过标签更新进展，实际活动时间以活动中心为准。", "",
                  *header(list(wishes)), row([len(entries) for entries in wishes.values()])]
    for label, entries in wishes.items():
        if entries:
            wish_lines.extend(["", f"## {label}", ""])
            wish_lines.extend(f"- [#{number}　{title}]({root}/issues/{number})" for number, title in sorted(entries, reverse=True))
    if not any(wishes.values()):
        wish_lines.extend(["", "目前还没有提议。欢迎说说你想参加的活动或希望改进的地方。"])
    save("wishes", "社区愿望清单", wish_lines)
    total_days = sum(len(m.days) for m in period.learners.values())
    reached = {item.author for item in social.notes.values() if item.readers}
    interactions = sum(item.messages + item.sent for item in social.stats.values())
    milestones = [("有人开始记录", len(newcomers), 1), ("100 位学员第一次打卡", len(newcomers), 100),
                  ("分享 1,000 篇笔记", len(social.notes), 1000), ("共同学习 5,000 人天", total_days, 5000),
                  ("留下 1,000 次交流", interactions, 1000), ("100 位作者收到回应", len(reached), 100),
                  ("一篇笔记收到 100 位同学的回应", max((len(n.readers) for n in social.notes.values()), default=0), 100)]
    connected = sum(bool(s.peers) for s in social.stats.values())
    pairs = sum(len(s.peers) for s in social.stats.values()) // 2
    mutual = sum(len(s.outgoing & s.incoming) for s in social.stats.values()) // 2
    first_notes = [social.notes[m.notes[-1].url] for m in period.learners.values() if m.notes]
    welcomed = sum(bool(n.readers) for n in first_notes)
    yearbook = [f"第 01 期　·　{period.start} 至 {period.end}　·　[每日看板](../../CHECKIN.md)　·　[感谢墙](thanks.md)", "",
                "## 我们怎样认识彼此", "",
                f"**{connected} 位**同学有过交流，共 **{pairs} 对**，其中 **{mutual} 对**互相回应过。"
                "每两位同学只计一对。", "",
                f"**{len(first_notes)} 位**同学分享过笔记，**{welcomed} 位**的第一篇笔记收到了回应。"
                "　[去回应一篇笔记](waiting.md)", "",
                "## 一起走过的里程碑", "", *header(["里程碑", "目前进度", "状态"])]
    for label, count, target in milestones:
        status = "已达成" if count >= target else "本期未达" if today > period.end else "进行中"
        yearbook.append(row([label, f"{count:,} / {target:,}", status]))
    yearbook.extend(["", "交流统计学员在别人档案的留言和给同学笔记点的表情。每篇笔记的回应人数按账号去重。", "",
                     "## 第一期共学纪念册" if today > period.end else "## 个人回顾", "",
                     "按 GitHub 用户名排序，点名字查看名片与徽章，点回顾可找到笔记导出工具。", ""])
    if newcomers:
        yearbook.extend(header(["学员", "第一天", "我的记录"]))
        for uid in period.members():
            person = period.learners[uid]
            if person.days:
                label = "结营报告" if today > period.end else "阶段回顾"
                yearbook.append(row([profile(period, uid), min(person.days), f"[{label}](../recaps/{uid}.md)"]))
    else:
        yearbook.append("完成第一次正式打卡后，个人回顾就会出现在这里。")
    save("yearbook", "共学成果", yearbook)
