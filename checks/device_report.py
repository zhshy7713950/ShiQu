"""Match a Shiqu -ShiquCheck device report to every public catalog URL."""
from hashlib import sha256
from pathlib import Path
import json
import sys


def verify(report):
    catalog = json.loads(Path("catalog/sources.json").read_text())["sources"]
    samples = {}
    for line in report.splitlines():
        if line.startswith("key="):
            item = dict(field.split("=", 1) for field in line.split())
            samples[item["key"]] = item
    passed = 0
    for source in catalog:
        key = sha256(source["url"].encode()).hexdigest()[:16]
        row = samples.get(key, {})
        ok = (row.get("enabled") == "true" and row.get("failures") == "0"
              and int(row.get("last", 0)) > 0 and row.get("sample") in ("full", "summary"))
        passed += ok
        print("PASS" if ok else "CHECK", source["name"], row.get("sample", "missing"))
    print(f"catalog traceable={passed}/{len(catalog)}")
    return len(catalog) == passed and "verified=" in report


if __name__ == "__main__":
    raise SystemExit(0 if verify(Path(sys.argv[1]).read_text()) else 1)
