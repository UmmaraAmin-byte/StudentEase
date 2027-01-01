FROM python:3.13-slim AS api
RUN pip install --no-cache-dir uv
WORKDIR /srv
# The app's user cannot write here, so without compiled files every start would compile everything again.
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY fetch_models.py ./
RUN python fetch_models.py
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY alembic.ini ./
COPY migrations migrations
COPY app app
RUN python -m compileall -q app migrations
RUN useradd --system --create-home app
USER app
EXPOSE 8000
# Only the web container can reach this port, so its forwarded address is trusted.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]

# The worker also needs LibreOffice, to read Word and PowerPoint files.
FROM api AS worker
USER root
RUN apt-get update \
  && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-impress fonts-liberation fonts-dejavu \
  && rm -rf /var/lib/apt/lists/*
USER app
CMD ["celery", "-A", "app.workers.tasks", "worker", "--loglevel=INFO", "--concurrency=3", \
  "--beat", "--schedule=/tmp/beat"]
