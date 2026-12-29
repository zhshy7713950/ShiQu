#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
mkdir -p .build/m5
cp catalog/sources.json .build/m5/m5-catalog.json
COPYFILE_DISABLE=1 tar czf .build/m5/shiqu-src.tar.gz checks/__init__.py checks/verify_restore.py server/*.py server/square.json -C server requirements.txt -C ../.build/m5 m5-catalog.json
