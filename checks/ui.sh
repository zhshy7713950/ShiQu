#!/bin/bash
# Run from project root. Pass an existing booted simulator UDID.
set -euo pipefail
device=${1:?Specify simulator UDID}
shift
.venv/bin/python -m checks.fixture &
fixture=$!
trap 'kill "$fixture" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$fixture"
xcodebuild -project Shiqu.xcodeproj -scheme Shiqu -derivedDataPath .build \
  -destination "platform=iOS Simulator,id=$device" -parallel-testing-enabled NO test "$@"
