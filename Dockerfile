FROM python:3.13.16-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# DATABASE_URL, SECRET_KEY and BASE_URL must be set when the container runs (the Deployment in the homelab repo).

WORKDIR /srv
COPY requirements.lock ./
RUN pip install -r requirements.lock

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini docker-entrypoint.sh ./
# Nothing is written to disk at runtime (all data is in Postgres): the root filesystem can be read-only.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
ENTRYPOINT ["./docker-entrypoint.sh"]
