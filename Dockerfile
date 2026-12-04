FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY manage.py ./
COPY patron ./patron

RUN useradd --system --no-create-home patron
USER patron

EXPOSE 8000

# Apply migrations on every start, so a new image needs no manual step.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn patron.wsgi --bind 0.0.0.0:8000"]
