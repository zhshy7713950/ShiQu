FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SHIQU_HOST=0.0.0.0 \
    SHIQU_PORT=8765 \
    SHIQU_DATA_DIR=/data

WORKDIR /app

COPY server/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY server ./server
RUN useradd -m -u 10001 shiqu && mkdir -p /data && chown -R shiqu:shiqu /app /data
USER shiqu

VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"SHIQU_PORT\",\"8765\")}/healthz', timeout=4).read()"

CMD ["python", "-m", "server", "serve"]
