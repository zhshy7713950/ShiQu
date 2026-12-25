#!/bin/bash
# Local acceptance only. Never takes a password in command-line arguments.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:$PATH"
if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.13
  uv pip install -r server/requirements.txt
fi
python=.venv/bin/python
device=$(xcrun simctl list devices available -j | "$python" -c '
import json,sys
devices = json.load(sys.stdin)["devices"]
phones = [d for key,group in devices.items() if "iOS-" in key for d in group if d["deviceTypeIdentifier"].split(".")[-1].startswith("iPhone")]
print(next((d["udid"] for d in phones if d["name"]=="拾趣 M1"),""))')
if [[ -z "$device" ]]; then
  device=$(xcrun simctl create "拾趣 M1" com.apple.CoreSimulator.SimDeviceType.iPhone-17)
fi
if ! "$python" -c '
from server.app import create_app
from server.storage import database
create_app(".data/demo",demo=True)
with database(".data/demo") as db:
    raise SystemExit(0 if db.execute("SELECT 1 FROM account").fetchone() else 1)
'; then
  echo "首次使用，请设置拾趣本地演示账号。"
  "$python" -m server init --demo
fi
xcrun simctl bootstatus "$device" -b
xcodebuild -quiet -project Shiqu.xcodeproj -scheme Shiqu -derivedDataPath .build \
  -configuration Debug -destination "platform=iOS Simulator,id=$device" build
xcrun simctl install "$device" .build/Build/Products/Debug-iphonesimulator/Shiqu.app
"$python" -m server serve --demo --nasa-ip "${SHIQU_NASA_IP:-192.0.66.108}" &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
sleep 1
kill -0 "$pid"
developer=$(xcode-select -p)
if [[ -d "$developer/../Applications/DeviceHub.app" ]]; then
  open "$developer/../Applications/DeviceHub.app" --args -CurrentDeviceUDID "$device"
  echo "如果只看到设备列表，请双击「拾趣 M1」。"
else
  open "$developer/Applications/Simulator.app" --args -CurrentDeviceUDID "$device"
fi
xcrun simctl launch --terminate-running-process "$device" local.shiyue.Shiqu
echo "请在模拟器里登录。验收结束后，在此窗口按 Control-C 停止服务。"
wait "$pid"
