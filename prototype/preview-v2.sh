#!/bin/sh
cd "$(dirname "$0")"
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --no-first-run --no-default-browser-check --disable-background-networking --user-data-dir="$(mktemp -d)" --hide-scrollbars --window-size=1290,940 --screenshot="$PWD/compare-v2.png" "file://$PWD/Shiqu-v2.html?sheet=1"
