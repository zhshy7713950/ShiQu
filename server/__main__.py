import argparse
import os
from getpass import getpass

import uvicorn

from .app import create_app
from .auth import initialize
from .net import safe_fetch

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["init", "reset", "serve"])
parser.add_argument("--demo", action="store_true")
parser.add_argument("--nasa-ip", default=os.getenv("SHIQU_NASA_IP"))
parser.add_argument("--hn-ip", default=os.getenv("SHIQU_HN_IP"))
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
    overrides = {}
    if options.nasa_ip:
        overrides["www.nasa.gov"] = options.nasa_ip
    if options.hn_ip:
        overrides["hn.algolia.com"] = options.hn_ip
    app = create_app(
        directory,
        demo=options.demo,
        fetch=lambda url, headers=None: safe_fetch(
            url, headers=headers, timeout=12.0, ip_overrides=overrides or None
        ),
        background=True,
        poll_interval=options.poll_interval,
    )
    uvicorn.run(app, host=options.host, port=options.port, access_log=False)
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
