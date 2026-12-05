FROM python:3.12-slim-trixie

# pg_dump must match the PostgreSQL 17 server in compose.yaml. restic encrypts the backups and
# writes them to off-site storage. Debian trixie ships both.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-client-17 restic \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    RESTIC_CACHE_DIR=/tmp/restic-cache

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY manage.py ./
COPY patron ./patron
COPY deploy ./deploy

RUN useradd --system --no-create-home patron
# deploy/start.sh collects the static files here at each start, as the patron user.
RUN mkdir /app/staticfiles && chown patron /app/staticfiles
USER patron

EXPOSE 8000

# Take a backup if an upgrade is pending, apply migrations, then start the web server.
CMD ["deploy/start.sh"]
