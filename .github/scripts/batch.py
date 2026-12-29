"""Keep the first update fast, coalesce bursts, always allow manual recovery."""
from datetime import datetime
import os
import subprocess

from checkin import END, ONE_DAY, TRIAL_START, ZONE


def should_build(event, now, last_at, author):
    if event in {"workflow_dispatch", "push"}:
        return True
    active = TRIAL_START <= now.date() <= END + ONE_DAY
    if not active:
        # Allow corrections after the program without running periodic builds forever.
        return event != "schedule"
    if last_at.date() != now.date():
        return True
    return author != "github-actions[bot]" or (now - last_at).total_seconds() >= 12 * 60


if __name__ == "__main__":
    time, author = subprocess.check_output(
        ["git", "log", "-1", "--format=%ct%n%an"], text=True).splitlines()
    run = should_build(os.environ["GITHUB_EVENT_NAME"], datetime.now(ZONE),
                       datetime.fromtimestamp(int(time), ZONE), author)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"run={str(run).lower()}", file=output)
