"""Reconcile an operator-reviewed Z2S/iPhone ledger with the release catalogue."""
import json
import sys
from pathlib import Path

from server.square import decode


def reason(row, proof):
    if not row["admitted"]:
        return "未准入"
    rounds = proof.get("z2s", [])[-2:]
    if len(rounds) < 2 or any(r.get("status") not in (200, 304) for r in rounds):
        return "缺两轮成功记录"
    first, second = rounds
    if not first.get("ts") or second.get("ts", 0) - first["ts"] < row["interval_sec"]:
        return "间隔不足"
    samples = [r.get("sample") for r in rounds if r["status"] == 200]
    if not proof.get("iphone") or proof["iphone"] not in samples or proof.get("opened") is not True:
        return "缺同一可读样本与原文或讨论核验"
    if not proof.get("publisher") or not proof.get("content") or proof.get("reviewed") is not True:
        return "缺主体、内容或负载复核"


def census(rows, records):
    effective, excluded = [], {}
    publishers, content = set(), set()
    for row in rows:
        name = row["name"]
        proof = records.get(name, {})
        issue = reason(row, proof)
        if issue:
            excluded[name] = issue
            continue
        publisher = proof["publisher"].strip().casefold()
        fingerprint = proof["content"].strip().casefold()
        if not publisher or not fingerprint or publisher in publishers or fingerprint in content:
            excluded[name] = "主体或内容重复、无效"
            continue
        publishers.add(publisher)
        content.add(fingerprint)
        effective.append(name)
    return dict(effective=effective, shortfall=max(0, 50-len(effective)), excluded=excluded)


if __name__ == "__main__":
    catalogue = decode(Path("server/square.json").read_text())
    rows = [dict(e.model_dump(), admitted=e.admitted) for e in catalogue.values()]
    records = json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else {}
    print(json.dumps(census(rows, records), ensure_ascii=False, indent=2))
