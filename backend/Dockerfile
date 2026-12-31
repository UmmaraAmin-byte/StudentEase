FROM python:3.13-slim
RUN pip install --no-cache-dir uv
WORKDIR /srv
ENV UV_LINK_MODE=copy PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY alembic.ini ./
COPY migrations migrations
COPY app app
RUN useradd --system app
USER app
EXPOSE 8000
# Only the web container can reach this port, so its forwarded address is trusted.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
