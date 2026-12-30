"""Summarize the owner's daily blind judgments. Amounts are integer micro-yuan."""

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

GROUPS = ("personal", "generic", "timeline")
RATES = {"saves": "reads", "repeats": "exposures", "novel": "recommended"}
METRICS = (
    *RATES,
    *RATES.values(),
    "sources",
    "mistakes",
    "relaxed",
    "free",
    "paid",
    "pending",
    "leaks",
)


def totals(days):
    scores = {k: sum(d["groups"][k]["worth"] for d in days) for k in GROUPS}
    n = len(days) * 10
    counts = {k: sum(d[k] for d in days) for k in METRICS}
    return dict(
        days=len(days),
        judged=n,
        worth=scores,
        rates={k: v / n if n else None for k, v in scores.items()},
        delta_pp=round((scores["personal"] - scores["generic"]) * 100 / n, 3)
        if n
        else None,
        flow={
            k: counts[k] / counts[v] if counts[v] else None for k, v in RATES.items()
        },
        totals=counts,
    )


def summarize(rows, improved=False):
    dates = set()
    samples = set()
    valid = []
    segments = defaultdict(list)
    months = Counter()
    blockers = set()
    if len({r["account"] for r in rows}) > 1:
        raise ValueError("Mixed accounts")
    today = datetime.now(timezone(timedelta(hours=8))).date()
    for r in rows:
        day = date.fromisoformat(r["day"])
        if day in dates or day > today or not r["account"] or r["human"] is not True:
            raise ValueError("Duplicate, future or non-human trial")
        if not r["sample"] or r["sample"] in samples:
            raise ValueError("Reused blind sample")
        if (
            datetime.fromtimestamp(r["created"], timezone(timedelta(hours=8))).date()
            != day
        ):
            raise ValueError("Wrong sample date")
        if not r["version"] or not r["build"].startswith(("1.1.", "1.2.", "1.3.")):
            raise ValueError("Missing candidate or algorithm")
        dates.add(day)
        samples.add(r["sample"])
        votes = r["votes"]
        if set(votes) != {
            str(pid) for k in GROUPS for pid in r["groups"][k]["ids"]
        } or any(type(v) is not bool for v in votes.values()):
            raise ValueError("Missing or unexpected judgments")
        for key in METRICS:
            if type(r[key]) is not int or r[key] < 0:
                raise ValueError(key)
        if any(r[k] > r[v] for k, v in RATES.items()):
            raise ValueError("Invalid flow")
        months[day.strftime("%Y-%m")] += r["paid"] + r["pending"]
        if r["leaks"]:
            blockers.add("blocked content")
        if r["paid"] and r["authorized"] is not True:
            blockers.add("unauthorized")
        if r["pending"]:
            blockers.add("unreconciled")
        for k in GROUPS:
            g = r["groups"][k]
            if (
                any(type(g[x]) is not int for x in ("count", "worth"))
                or not 0 <= g["worth"] <= g["count"] <= 10
                or len(set(g["ids"])) != g["count"]
                or len(g["ids"]) != g["count"]
                or sum(votes[str(pid)] for pid in g["ids"]) != g["worth"]
            ):
                raise ValueError(k)
        if any(r["groups"][k]["count"] != 10 for k in GROUPS):
            continue
        valid.append(r)
        segments[(r["build"], r["version"])].append(r)
    if any(v > 10000000 for v in months.values()):
        blockers.add("budget")
    if len({r["version"] for r in valid}) > 1:
        blockers.add("recheck algorithm changes separately")
    result = totals(valid)
    missing = max(0, 14 - len(valid))
    return dict(
        **result,
        missing=missing,
        months=months,
        blockers=sorted(blockers),
        ready=not missing
        and not blockers
        and result["delta_pp"] > 0
        and improved is True,
        segments=[
            dict(build=b, version=v, **totals(days))
            for (b, v), days in segments.items()
        ],
    )


def judge(request, ask):
    path = "/v1/recommendations/comparisons"
    blind = request("POST", path, None)
    votes = {}
    for item in blind["items"]:
        pid = str(item["id"])
        if pid in votes:
            continue
        text = " · ".join(
            "".join(ch for ch in str(item[k]) if ch.isprintable())
            for k in ("title", "source", "excerpt")
        )
        answer = ""
        while answer not in ("y", "n"):
            answer = ask(f"{text} 值得读吗？[y/n] ").strip().lower()
        votes[pid] = answer == "y"
    result = request("PUT", path + "/" + blind["sample"], votes)
    day = datetime.fromtimestamp(result["created"], timezone(timedelta(hours=8))).date()
    return dict(
        result, day=day.isoformat(), sample=blind["sample"], votes=votes, human=True
    )


def record(path, metadata):
    from getpass import getpass
    from http.client import HTTPConnection
    from pathlib import Path

    token = getpass("仅限本机或已转发的 NAS 会话令牌 ")

    def request(method, url, body):
        conn = HTTPConnection("127.0.0.1", 8765, timeout=60)
        try:
            conn.request(
                method,
                url,
                json.dumps(body) if body is not None else None,
                {
                    "Authorization": "Bearer " + token,
                    "Content-Type": "application/json",
                },
            )
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError(response.status)
            return json.load(response)
        finally:
            conn.close()

    daily = json.loads(Path(metadata).read_text())
    file = Path(path)
    rows = (
        [json.loads(line) for line in file.read_text().splitlines()]
        if file.exists()
        else []
    )
    entry = {**daily, **judge(request, input)}
    summarize(rows + [entry])
    with file.open("a") as out:
        out.write(json.dumps(entry) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file")
    parser.add_argument(
        "--improved", action="store_true", help="Only after explicit owner confirmation"
    )
    parser.add_argument("--record", metavar="DAILY_METADATA")
    args = parser.parse_args()
    if args.record:
        record(args.file, args.record)
    with open(args.file) as stream:
        print(
            json.dumps(
                summarize([json.loads(line) for line in stream], args.improved),
                indent=2,
            )
        )
