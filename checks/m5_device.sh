#!/bin/bash
# Run from repository root with the connected iPhone's name or identifier.
set -euo pipefail
device=${1:?Specify a connected iPhone}
bundle=local.shiyue.Shiqu
mkdir -p .build
dir=$(mktemp -d .build/m5-check.XXXXXX)
read_report() {
  xcrun devicectl device copy from --device "$device" --domain-type appDataContainer \
    --domain-identifier "$bundle" --source Documents/m5-check.txt --destination "$dir/report.txt" >/dev/null
}
old=""
if read_report 2>/dev/null; then old=$(head -1 "$dir/report.txt"); fi
xcrun devicectl device process launch --device "$device" --terminate-existing "$bundle" -- -ShiquCheck
for attempt in {1..25}; do
  sleep 4
  if read_report && [[ "$(head -1 "$dir/report.txt")" != "$old" ]] && grep -q '^verified=' "$dir/report.txt"; then
    cat "$dir/report.txt"
    echo
    .venv/bin/python -m checks.device_report "$dir/report.txt"
    exit 0
  fi
done
echo "No completed report. Inspect $dir/report.txt" >&2
exit 1
