import argparse
import json
import os
from getpass import getpass
from pathlib import Path

import uvicorn

from . import maintenance, vault
from .app import VERSION, create_app
from .auth import initialize
from .extract import feed_size_limit
from .net import safe_fetch
from .source import import_catalog
from .storage import migrate

parser = argparse.ArgumentParser()
parser.add_argument(
    "command", choices=["init", "reset", "serve", "import-sources", "cleanup", "backup", "restore"]
)
parser.add_argument("--demo", action="store_true")
parser.add_argument("--nasa-ip", default=os.getenv("SHIQU_NASA_IP"))
parser.add_argument("--hn-ip", default=os.getenv("SHIQU_HN_IP"))
parser.add_argument("--file", default="catalog/sources.json")
parser.add_argument("--output", default=None)
parser.add_argument("--backup", default=None)
parser.add_argument("--target-dir", default=None)
parser.add_argument(
    "--retention-days",
    type=int,
    default=int(os.getenv("SHIQU_RETENTION_DAYS", str(maintenance.DEFAULT_RETENTION_DAYS))),
)
parser.add_argument(
    "--media-max-bytes",
    type=int,
    default=int(os.getenv("SHIQU_MEDIA_CACHE_MAX_BYTES", str(maintenance.DEFAULT_MEDIA_MAX_BYTES))),
)
parser.add_argument("--host", default=os.getenv("SHIQU_HOST", "127.0.0.1"))
parser.add_argument("--port", type=int, default=int(os.getenv("SHIQU_PORT", "8765")))
parser.add_argument("--data-dir", default=os.getenv("SHIQU_DATA_DIR"))
parser.add_argument(
    "--poll-interval",
    type=float,
    default=max(5.0, float(os.getenv("SHIQU_POLL_INTERVAL", "30"))),
)
options = parser.parse_args()
if options.poll_interval < 5.0:
    options.poll_interval = 5.0
directory = options.data_dir or (".data/demo" if options.demo else ".data/library")
if options.command == "serve":
    release_catalog = Path("/app/m5-catalog.json")
    observe = directory == "/shiqu/data" and release_catalog.is_file()
    if observe:
        from .observation import Observation, snapshot
        snapshot(directory)
    overrides = {}
    if options.nasa_ip:
        overrides["www.nasa.gov"] = options.nasa_ip
    if options.hn_ip:
        overrides["hn.algolia.com"] = options.hn_ip
    raw_overrides = os.getenv("SHIQU_IP_OVERRIDES", "")
    for pair in raw_overrides.split(","):
        if "=" in pair:
            host, ip = pair.split("=", 1)
            if host.strip() and ip.strip():
                overrides[host.strip().lower()] = ip.strip()
    app = create_app(
        directory,
        demo=options.demo,
        fetch=lambda url, headers=None: safe_fetch(
            url, headers=headers, timeout=12.0, ip_overrides=overrides or None,
            max_bytes=feed_size_limit(url),
        ),
        archives=os.getenv("SHIQU_ARCHIVES")=="1",
        background=True,
        backup_dir=os.getenv("SHIQU_BACKUP_DIR"),
        backup_volume=os.getenv("SHIQU_BACKUP_VOLUME"),
        poll_interval=options.poll_interval,
        media_max_bytes=options.media_max_bytes,
    )
    if observe:
        app.state.observation = Observation(directory, release_catalog)
    uvicorn.run(app, host=options.host, port=options.port, access_log=False)
elif options.command == "import-sources":
    migrate(directory)
    payload = json.loads(Path(options.file).read_text(encoding="utf-8"))
    entries = payload["sources"] if isinstance(payload, dict) else payload
    result = import_catalog(directory, entries)
    print(json.dumps(result, ensure_ascii=False))
elif options.command == "cleanup":
    migrate(directory)
    result = maintenance.cleanup(
        directory,
        retention_days=options.retention_days,
        media_max_bytes=options.media_max_bytes,
    )
    print(json.dumps(result, ensure_ascii=False))
elif options.command == "backup":
    if not options.output:
        raise SystemExit("请指定 --output <备份目录>")
    try:
        if options.output.endswith(".tar.gz"):
            result = maintenance.backup_library(directory, options.output, version=VERSION)
        else:
            result = vault.backup(directory, options.output)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
    print(json.dumps(result, ensure_ascii=False))
elif options.command == "restore":
    if not options.backup or not options.target_dir:
        raise SystemExit("请指定 --backup <清单或旧包或完整ZIP> --target-dir <未创建的新目录>")
    try:
        result = vault.restore(options.backup, options.target_dir, vault.current_catalog(directory))
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
    print(json.dumps(result, ensure_ascii=False))
else:
    name = input("账号：")
    password = getpass("密码（至少 12 位）：")
    if getpass("再次输入密码：") != password:
        raise SystemExit("两次输入不一致")
    try:
        initialize(directory, name, password, reset=options.command == "reset")
    except ValueError as error:
        raise SystemExit(str(error))
    print("已设置本地账号")
