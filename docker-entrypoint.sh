#!/bin/sh
set -e
python -m app.cli wait-for-db 60
alembic upgrade head
# No proxy headers: the client address comes from CF-Connecting-IP (app/web/deps.py).
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 \
  --no-proxy-headers --no-server-header "$@"
