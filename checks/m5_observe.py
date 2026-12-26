"""Summarize the first 24 hours in a Z2S m5.jsonl export, starting with the selected build."""
import argparse
from statistics import median
import json
from pathlib import Path


def summarize(path, start):
    records = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    records = [r for r in records if r["ts"] >= start]
    if not records:
        raise ValueError("No samples from the selected build")
    start = records[0]["ts"]
    stop = next((i+1 for i,r in enumerate(records) if r["ts"] >= start + 86400), len(records))
    records = records[:stop]
    release = records[0].get("release")
    if not release or any(r.get("release") != release for r in records):
        raise ValueError("Missing or mixed release fingerprints")
    # Counters restart with each new process. Count only its latest snapshot.
    by_boot = {r["boot"]: r for r in records}
    def delta(field):
        return sum(r[field] for r in by_boot.values()) - records[0][field]
    attempts = delta("attempts")
    errors = delta("errors")
    gaps = [b["ts"] - a["ts"] for a,b in zip(records,records[1:])]
    if any(gap < 0 or gap > 1800 for gap in gaps):
        raise ValueError("Clock reversed or gap exceeds two sample periods")
    rounds = {}
    for row in records:
        for source in row["usable"]:
            ts = row["success"].get(str(source))
            if ts and start <= ts <= row["ts"]:
                rounds.setdefault(source, set()).add(ts)
    reads = {k: [v for r in records for v in r.get("read_ms", {}).get(k, [])] for k in ("on","off")}
    load = {}
    for key, enabled in (("off", False), ("on", True)):
        samples = [r for r in records if r.get("ai_enabled") is enabled]
        if samples:
            load[key] = {
                "samples": len(samples),
                "max_queue": max(r["queue"] for r in samples),
                "max_interval_cpu_percent": max(r["cpu_pct"] for r in samples),
                "peak_process_kib": max(r["peak_kib"] for r in samples),
                "disk_bytes": samples[-1]["disk_bytes"],
            }
    return {
        "load": load,
        "max_queue": max((r["queue"] for r in records if "queue" in r), default=None),
        "end_queue": records[-1].get("queue"),
        "disk_growth_bytes": (records[-1]["disk_bytes"] - records[0]["disk_bytes"]
                              if all("disk_bytes" in r for r in records) else None),
        "read_median_ms": {k: median(v) if v else None for k,v in reads.items()},
        "read_samples": {k: len(v) for k,v in reads.items()},
        "release": release,
        "two_round_ids": sorted(k for k,v in rounds.items() if len(v) >= 2 and k in records[-1]["usable"]),
        "seconds_observed": records[-1]["ts"] - records[0]["ts"],
        "samples": len(records),
        "largest_gap_sec": max(gaps, default=0),
        "restarts": len(by_boot)-1,
        "max_interval_cpu_percent": max(r["cpu_pct"] for r in records),
        "peak_process_kib": max(r["peak_kib"] for r in records),
        "scheduled_attempts": attempts, "scheduled_errors": errors,
        "scheduled_error_rate": errors / attempts if attempts else None,
        "added": delta("added"),
        "min_usable": min(len(r["usable"]) for r in records),
        "latest_usable": len(records[-1]["usable"]),
        "latest_update": records[-1]["updated"],
        "overdue_samples": sum(bool(r["overdue"]) for r in records),
        "disk_wakes": None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("log")
    parser.add_argument("--start", required=True, type=int)
    parser.add_argument("--disk-wakes", type=int, help="Verified Z2S system log count for this window")
    args = parser.parse_args()
    result = summarize(args.log, args.start)
    result["disk_wakes"] = args.disk_wakes
    print(json.dumps(result, indent=2))
    if result["seconds_observed"] < 86400:
        raise SystemExit("Less than 24 hours of evidence")
    if args.disk_wakes is None or args.disk_wakes < 0:
        raise SystemExit("Missing Z2S disk wake evidence")
