"""Portable personal SVG with a 60-day, Sunday-first journal grid."""
from html import escape

from checkin import streaks

INK = "#163d3a"
SOFT = "#4b6765"
COLORS = ("#e0e9e4", "#a8ddc0", "#37aa82", "#09634f")


def render_card(person, period, stats, award_count):
    _, best = streaks(person.days, period.end, period.end)
    notes = {n.day for n in person.notes}
    login = escape(person.login)
    alt = f"{login} 的 PQC 共学名片，学习 {len(person.days)} 天，笔记 {len(person.notes)} 篇，最长连续 {best} 天"
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="840" height="338" viewBox="0 0 840 338" '
        'role="img" aria-labelledby="title description">',
        f'<title id="title">{alt}</title>',
        '<desc id="description">每列一周，从上到下是周日至周六。深绿色为写笔记且当天参与交流。</desc>',
        '<rect width="840" height="338" rx="20" fill="#f5f9f5"/>',
        '<rect x="1" y="1" width="838" height="336" rx="19" fill="none" stroke="#d4e2da"/>',
        '<g font-family="Inter, -apple-system, BlinkMacSystemFont, Segoe UI, PingFang SC, '
        'Microsoft YaHei, Noto Sans CJK SC, sans-serif">',
    ]

    def label(x, y, value, size, weight=500, color=INK, align="start"):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'text-anchor="{align}" fill="{color}">{value}</text>')

    parts.append('<path d="M36 42l8 8 17-19" fill="none" stroke="#098368" '
                 'stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
    label(74, 47, "PQC STUDY　/　01", 17, 700, COLORS[3])
    label(804, 47, f"{period.start:%Y.%m.%d} — {period.end:%m.%d}", 16, 600, SOFT, "end")
    parts.append('<path d="M36 68H804M466 90V308" stroke="#c9dcd2"/>')
    font = max(13, min(34, 550 // (len(login) + 1)))
    label(36, 111, "@" + login, font, 700)
    for i, (value, caption) in enumerate(((len(person.days), "累计学习 · 天"), (best, "最长连续 · 天"),
                                         (len(person.notes), "分享笔记 · 篇"), (award_count, "纪念徽章 · 枚"))):
        x, y = 36 + 207 * (i % 2), 173 + 86 * (i // 2)
        label(x, y, value, 35, 700)
        label(x, y + 26, caption, 15, 500, SOFT)

    for i in range(9):
        label(549 + i * 28, 101, f"W{i + 1}", 12, 600, SOFT, "middle")
    for i, weekday in enumerate("日一二三四五六"):
        label(513, 126 + i * 23, weekday, 12, 500, SOFT, "middle")
    levels = ("无打卡", "打卡", "笔记", "笔记和交流")
    for i, day in enumerate(period.dates):
        level = 0 if day not in person.days else 1 if day not in notes else 2 + int(day in stats.active_days)
        x, y = 539 + 28 * (i // 7), 112 + 23 * (i % 7)
        parts.append(f'<rect x="{x}" y="{y}" width="20" height="18" rx="4" fill="{COLORS[level]}">'
                     f'<title>{day} · {levels[level]}</title></rect>')
    for i, x in enumerate((501, 578, 644, 708)):
        parts.append(f'<rect x="{x}" y="291" width="12" height="12" rx="2" fill="{COLORS[i]}"/>')
        label(x + 18, 302, levels[i], 12, 500, SOFT)
    return "\n".join(parts + ["</g>", "</svg>"]) + "\n"
