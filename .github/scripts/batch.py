"""Run events immediately. Only scheduled catch-up jobs have a date window."""
from datetime import datetime
import os

from checkin import END, ONE_DAY, TRIAL_START, ZONE


def should_build(event, now):
    # The shared Actions concurrency group coalesces pending full rebuilds.
    return event != "schedule" or TRIAL_START <= now.date() <= END + ONE_DAY


if __name__ == "__main__":
    run = should_build(os.environ["GITHUB_EVENT_NAME"], datetime.now(ZONE))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"run={str(run).lower()}", file=output)
