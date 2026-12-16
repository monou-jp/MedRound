# MedRound - 試用・小規模運用向けコンテナ
#   docker compose up -d       → http://localhost:8080/
#   初期設定のセットアップトークンは `docker compose logs medround` に表示されます
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEDROUND_HOST=0.0.0.0 \
    MEDROUND_PORT=8080 \
    MEDROUND_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt

COPY manage.py LICENSE LICENSING.md THIRD_PARTY_NOTICES.md ./
COPY medround ./medround
COPY sample_data ./sample_data

RUN useradd --system --uid 10001 --home-dir /app medround \
    && mkdir -p /data && chown medround /data
USER medround
VOLUME ["/data"]
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)" || exit 1

CMD ["python", "manage.py", "run"]
