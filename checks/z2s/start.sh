set -eu
umask 077
mkdir -p /app /shiqu/data
cd /app
tar xzf /shiqu/shiqu-src.tar.gz
if ! python -c 'from pathlib import Path as P; p=P("/shiqu/pkgs/installed.txt"); exit(not (p.exists() and p.read_bytes()==P("requirements.txt").read_bytes()))'; then
  pip install --disable-pip-version-check --retries 2 --no-cache-dir --upgrade --target /shiqu/pkgs -r requirements.txt || pip install --disable-pip-version-check --no-cache-dir --upgrade --target /shiqu/pkgs -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
  cp requirements.txt /shiqu/pkgs/installed.txt
fi
if [ ! -f /shiqu/data/m2.done ]; then
  python -u /shiqu/probe.py &
fi
exec python -m server serve
