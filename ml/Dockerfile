FROM python:3.13-slim
RUN pip install --no-cache-dir uv
WORKDIR /srv
ENV UV_LINK_MODE=copy PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY features features
COPY service service
COPY models models
RUN useradd --system app
USER app
EXPOSE 8100
# Only the backend can reach this port.
CMD ["uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8100"]
